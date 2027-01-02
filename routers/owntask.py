"""Вкладка «Задания» для owntask (РЛЭ/НлЭС)."""
import asyncio
import json
from datetime import date, datetime
from urllib.parse import quote

from litestar import Router
from litestar.connection import Request
from litestar.enums import RequestEncodingType
from litestar.exceptions import NotAuthorizedException
from litestar.handlers import get, patch, post
from litestar.params import Body
from litestar.response import Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from data.config import async_session_factory, sand_session_factory
from deps import get_current_user, require_auth
from services.inbound import (
    FULL_DEPT, status as inbound_status, import_new as inbound_import, sync_fields as inbound_sync,
    upload_batch as inbound_upload_batch, upload_options as inbound_upload_options,
)
from services.print_forms import build_registry_xlsx, build_vedomost_xlsx
from services.reestr import max_reestr_seq, reestr_code, reestr_sort_key
from services.assignees import resolve_device_user_names
from services.rks_mytrago_report import build_report_xlsx, fetch_report_rows, report_filename
from services.rks import (COEXECUTOR_REQUIRED_WORKS, NO_EXECUTION, normalize_report_work_type,
                          report_norm_for_no_execution, report_norm_for_work, report_work_options)
from services.task_rollback import rollback_completed_task

ADMIN_ROLES = ("администратор", "специалист")
WORKER_DEPTS = ("Всеволожское отделение", "Сертоловское отделение")


def _dept_key(name: str | None) -> str:
    """Первое слово отделения: «Петродворцовое ОСЭ для БФЛ» → «петродворцовое»."""
    return (name or '').strip().split()[0].lower() if (name or '').strip() else ''


def _task_visible(user, row) -> bool:
    """Зона видимости owntask: админ — всё, остальные — отделение.
    Операторы видят как начальники (без фильтра по локале)."""
    role = getattr(user, 'effective_role', None)
    if role in ADMIN_ROLES:
        return True
    if not getattr(user, 'dept', None):
        return False
    if _dept_key(row['department']) != _dept_key(user.dept):
        return False
    return True


async def _ensure_own_assignees(sand_session) -> None:
    await sand_session.execute(text(
        "CREATE TABLE IF NOT EXISTS owntask_assignees ("
        "task_number TEXT NOT NULL, assignee TEXT NOT NULL, assigned_at TEXT, "
        "PRIMARY KEY (task_number, assignee))"
    ))
    await sand_session.execute(text(
        "INSERT OR IGNORE INTO owntask_assignees (task_number, assignee, assigned_at) "
        "SELECT task_number, assignee, updated_at FROM owntask "
        "WHERE assignee IS NOT NULL AND assignee <> ''"
    ))


async def _set_own_assignees(sand_session, task_number: str, executors: list[str]) -> None:
    await _ensure_own_assignees(sand_session)
    await sand_session.execute(text(
        "DELETE FROM owntask_assignees WHERE task_number = :tn"), {"tn": task_number})
    for name in executors:
        await sand_session.execute(text(
            "INSERT OR IGNORE INTO owntask_assignees (task_number, assignee, assigned_at) "
            "VALUES (:tn, :name, datetime('now'))"), {"tn": task_number, "name": name})


def _own_status_after_report_sql(no_report_status: str) -> str:
    """SQL-выражение статуса owntask: реестр и последний отчёт важнее назначения."""
    return f"""
        CASE
            WHEN TRIM(COALESCE(reestr_number, '')) <> '' THEN 'Отправлено'
            WHEN COALESCE((
                SELECT r.status FROM rks_mobile_reports r
                WHERE r.task_number = owntask.task_number
                ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1
            ), '') = 'выполнено' THEN 'Выполнено'
            WHEN EXISTS (
                SELECT 1 FROM rks_mobile_reports r
                WHERE r.task_number = owntask.task_number
            ) THEN 'В работе'
            ELSE '{no_report_status}'
        END
    """


async def _require_admin(request: Request, db_session: AsyncSession):
    user = await get_current_user(request, db_session)
    if not user:
        raise NotAuthorizedException()
    return user


async def _executor_options(db_session: AsyncSession, user) -> list[str]:
    if getattr(user, 'effective_role', None) in ADMIN_ROLES:
        rows = await db_session.execute(text(
            "SELECT full_name FROM users WHERE position IN "
            "('Инженер 1 категории','Инженер 2 категории','Контролёр') ORDER BY full_name"))
    else:
        if not getattr(user, 'dept', None):
            return []
        rows = await db_session.execute(text(
            "SELECT full_name FROM users WHERE position IN "
            "('Инженер 1 категории','Инженер 2 категории','Контролёр') "
            "AND dept LIKE :dept_prefix ORDER BY full_name"),
            {"dept_prefix": f"{_dept_key(user.dept).capitalize()}%"})
    return [r[0] for r in rows]


async def _executor_details(db_session: AsyncSession, user) -> list[dict]:
    if getattr(user, 'effective_role', None) in ADMIN_ROLES:
        rows = await db_session.execute(text(
            "SELECT full_name, dept FROM users WHERE position IN "
            "('Инженер 1 категории','Инженер 2 категории','Контролёр') ORDER BY dept, full_name"))
    else:
        if not getattr(user, 'dept', None):
            return []
        rows = await db_session.execute(text(
            "SELECT full_name, dept FROM users WHERE position IN "
            "('Инженер 1 категории','Инженер 2 категории','Контролёр') "
            "AND dept LIKE :dept_prefix ORDER BY dept, full_name"),
            {"dept_prefix": f"{_dept_key(user.dept).capitalize()}%"})
    return [{"full_name": r[0], "dept": r[1]} for r in rows]


@get("/owntask/execution", guards=[require_auth])
async def api_own_execution(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_admin(request, db_session)
    executors = await _executor_options(db_session, user)
    executor_details = await _executor_details(db_session, user)
    report_work_type_options = await report_work_options(db_session)

    qp = request.query_params
    page = max(1, int(qp.get("page", "1") or 1))
    page_size = min(200, max(1, int(qp.get("page_size", "50") or 50)))
    search = (qp.get("search") or "").strip().lower()
    work_type = (qp.get("work_type") or "").strip()
    status = (qp.get("status") or "").strip()
    executor_filter = (qp.get("executor") or "").strip()
    department_filter = (qp.get("department") or "").strip()
    district_raw = (qp.get("district") or "").strip()
    districts = [part.strip() for part in district_raw.split("|") if part.strip()]
    tag = (qp.get("tag") or "").strip()
    fl_yul = (qp.get("fl_yul") or "").strip()
    done_from = (qp.get("done_from") or "").strip()
    done_to = (qp.get("done_to") or "").strip()
    reestr_filter = (qp.get("reestr") or "").strip()
    sort = (qp.get("sort") or "id").strip()
    desc = (qp.get("dir") or "asc").lower() == "desc"

    where: list[str] = []
    params: dict = {}
    role = getattr(user, "effective_role", None)
    if role not in ADMIN_ROLES:
        if not getattr(user, "dept", None):
            where.append("1=0")
        else:
            where.append("TRIM(department) LIKE :dept_prefix")
            params["dept_prefix"] = f"{_dept_key(user.dept).capitalize()}%"
    if search:
        where.append(
            "ulower(COALESCE(note,'') || ' ' || COALESCE(consumer_name,'') || ' ' || "
            "COALESCE(address,'') || ' ' || COALESCE(task_number,'') || ' ' || "
            "COALESCE(contract_number,'') || ' ' || COALESCE(meter_serial,'')) LIKE :search"
        )
        params["search"] = f"%{search}%"
    if work_type:
        where.append("work_type = :work_type")
        params["work_type"] = work_type
    if status == "Недопуск":
        where.append(
            "EXISTS (SELECT 1 FROM rks_mobile_reports r "
            "WHERE r.task_number = owntask.task_number AND r.result = 'недопуск')"
        )
    elif status:
        where.append("status = :status")
        params["status"] = status
    if executor_filter:
        where.append("EXISTS (SELECT 1 FROM owntask_assignees a WHERE a.task_number = owntask.task_number AND a.assignee = :executor)")
        params["executor"] = executor_filter
    if department_filter:
        where.append("department = :department")
        params["department"] = department_filter
    if districts:
        placeholders = ", ".join(f":district{i}" for i in range(len(districts)))
        where.append(f"(settlement IN ({placeholders}) OR district IN ({placeholders}))")
        params.update({f"district{i}": value for i, value in enumerate(districts)})
    if tag == "__none__":
        where.append("(tag IS NULL OR TRIM(tag) IN ('', '[]'))")
    elif tag:
        where.append("tag LIKE :tag")
        params["tag"] = f'%{tag}%'
    if fl_yul:
        where.append("fl_yul = :fl_yul")
        params["fl_yul"] = fl_yul
    latest_done_sql = (
        "(SELECT r.done_day FROM rks_mobile_reports r "
        "WHERE r.task_number = owntask.task_number "
        "ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1)"
    )
    latest_norm_sql = (
        "(SELECT r.norm FROM rks_mobile_reports r "
        "WHERE r.task_number = owntask.task_number "
        "ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1)"
    )
    latest_device_sql = (
        "(SELECT r.device_id FROM rks_mobile_reports r "
        "WHERE r.task_number = owntask.task_number "
        "ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1)"
    )
    latest_task_report_sql = (
        "(SELECT r.task_report FROM rks_mobile_reports r "
        "WHERE r.task_number = owntask.task_number "
        "ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1)"
    )
    latest_network_type_sql = (
        "(SELECT r.network_object_type FROM rks_mobile_reports r "
        "WHERE r.task_number = owntask.task_number "
        "ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1)"
    )
    latest_co_executor_sql = (
        "(SELECT r.co_executor FROM rks_mobile_reports r "
        "WHERE r.task_number = owntask.task_number "
        "ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1)"
    )
    nedopusk_count_sql = (
        "(SELECT COUNT(*) FROM rks_mobile_reports r "
        "WHERE r.task_number = owntask.task_number AND r.result = 'недопуск')"
    )
    if done_from:
        where.append(f"NULLIF({latest_done_sql}, '') IS NOT NULL AND {latest_done_sql} >= :done_from")
        params["done_from"] = done_from
    if done_to:
        where.append(f"NULLIF({latest_done_sql}, '') IS NOT NULL AND {latest_done_sql} <= :done_to")
        params["done_to"] = done_to
    if reestr_filter:
        where.append("reestr_number = :reestr")
        params["reestr"] = reestr_filter

    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    sort_columns = {
        "task_number": "CAST(substr(task_number, 1, instr(task_number, '-') - 1) AS INTEGER)",
        "created_at": "created_at", "due_date": "due_date", "work_type_in_task": "work_type",
        "subscriber_name": "consumer_name", "address": "address", "status": "status",
        "executor": "(SELECT MIN(assignee) FROM owntask_assignees a WHERE a.task_number = owntask.task_number)", "admin_district": "COALESCE(NULLIF(settlement, ''), district)",
        "tag": "tag", "id": "id",
    }
    order_col = sort_columns.get(sort, "id")
    order_sql = f"ORDER BY {order_col} {'DESC' if desc else 'ASC'}"

    async with sand_session_factory() as sand_session:
        await _ensure_own_assignees(sand_session)
        total = (await sand_session.execute(text(f"SELECT COUNT(*) FROM owntask{where_sql}"), params)).scalar() or 0
        matching_ids = [r[0] for r in (await sand_session.execute(text(
            f"SELECT task_number FROM owntask{where_sql} ORDER BY id"), params)).all()]
        rows = (await sand_session.execute(text(
            f"SELECT *, {latest_done_sql} AS last_done_day, {latest_norm_sql} AS last_norm, "
            f"{latest_device_sql} AS last_device_id, {latest_task_report_sql} AS last_task_report, "
            f"{latest_network_type_sql} AS last_network_object_type, "
            f"{latest_co_executor_sql} AS last_co_executor, "
            f"{nedopusk_count_sql} AS nedopusk_count "
            f"FROM owntask{where_sql} {order_sql} LIMIT :limit OFFSET :offset"),
            {**params, "limit": page_size, "offset": (page - 1) * page_size})).mappings().all()
        completed_device_ids = {
            r["last_device_id"] for r in rows
            if r["status"] in ("Выполнено", "Отправлено") and r.get("last_device_id")
        }
        device_user_names = await resolve_device_user_names(
            sand_session, db_session, completed_device_ids
        )

        row_tns = [r["task_number"] for r in rows]
        assignees_by_task: dict[str, list[str]] = {}
        if row_tns:
            names = ", ".join(f":a{i}" for i in range(len(row_tns)))
            for a in (await sand_session.execute(text(
                f"SELECT task_number, assignee FROM owntask_assignees "
                f"WHERE task_number IN ({names}) ORDER BY assigned_at, assignee"),
                {f"a{i}": tn for i, tn in enumerate(row_tns)})).mappings():
                assignees_by_task.setdefault(a["task_number"], []).append(a["assignee"])
        option_params = dict(params)
        for key in ("search", "work_type", "status", "executor", "department", "district", "tag"):
            option_params.pop(key, None)
        base_where = []
        if role not in ADMIN_ROLES:
            if not getattr(user, "dept", None):
                base_where.append("1=0")
            else:
                base_where.append("TRIM(department) LIKE :dept_prefix")
                option_params["dept_prefix"] = f"{_dept_key(user.dept).capitalize()}%"
        option_where = (" WHERE " + " AND ".join(base_where)) if base_where else ""
        work_types = [r[0] for r in (await sand_session.execute(text(
            f"SELECT DISTINCT work_type FROM owntask{option_where} AND work_type IS NOT NULL AND work_type <> '' ORDER BY work_type"
            if option_where else f"SELECT DISTINCT work_type FROM owntask WHERE work_type IS NOT NULL AND work_type <> '' ORDER BY work_type"),
            option_params)).all()]
        statuses = [r[0] for r in (await sand_session.execute(text(
            f"SELECT DISTINCT status FROM owntask{option_where} AND status IS NOT NULL AND status <> '' ORDER BY status"
            if option_where else f"SELECT DISTINCT status FROM owntask WHERE status IS NOT NULL AND status <> '' ORDER BY status"),
            option_params)).all()]
        districts = [r[0] for r in (await sand_session.execute(text(
            f"SELECT DISTINCT COALESCE(NULLIF(settlement, ''), district) AS d FROM owntask{option_where} AND COALESCE(NULLIF(settlement, ''), district) IS NOT NULL ORDER BY d"
            if option_where else f"SELECT DISTINCT COALESCE(NULLIF(settlement, ''), district) AS d FROM owntask WHERE COALESCE(NULLIF(settlement, ''), district) IS NOT NULL ORDER BY d"),
            option_params)).all()]
        departments = [r[0] for r in (await sand_session.execute(text(
            f"SELECT DISTINCT department FROM owntask{option_where} AND department IS NOT NULL AND department <> '' ORDER BY department"
            if option_where else f"SELECT DISTINCT department FROM owntask WHERE department IS NOT NULL AND department <> '' ORDER BY department"),
            option_params)).all()]
        tag_values = [r[0] for r in (await sand_session.execute(text(
            f"SELECT tag FROM owntask{option_where} AND tag IS NOT NULL AND tag <> ''"
            if option_where else f"SELECT tag FROM owntask WHERE tag IS NOT NULL AND tag <> ''"),
            option_params)).all()]

    tags: set[str] = set()
    for raw_tag in tag_values:
        try:
            parsed = json.loads(raw_tag)
            if isinstance(parsed, list):
                tags.update(str(x).strip() for x in parsed if str(x).strip())
            else:
                tags.add(str(parsed).strip())
        except Exception:
            tags.update(x.strip() for x in str(raw_tag).split(",") if x.strip())

    out = []
    for r in rows:
        if not _task_visible(user, r):
            continue
        executor_list = assignees_by_task.get(r["task_number"]) or []
        if r["status"] in ("Выполнено", "Отправлено"):
            winner = device_user_names.get(r.get("last_device_id"))
            if winner:
                executor_list = [winner]
            elif executor_list:
                executor_list = executor_list[:1]
        executor = executor_list[0] if executor_list else None
        try:
            row_tags = json.loads(r["tag"]) if r["tag"] else []
            if not isinstance(row_tags, list):
                row_tags = [str(row_tags)]
        except Exception:
            row_tags = [x.strip() for x in str(r["tag"] or "").split(",") if x.strip()]
        row_tags = [str(t).strip() for t in row_tags if str(t).strip()]
        report_short = (
            normalize_report_work_type(
                r.get("last_task_report"), r["work_type"], r["task_type"], r["phase"],
                r.get("last_network_object_type"),
            )
            if r["status"] in ("Выполнено", "Отправлено") else None
        )
        out.append({
            "task_number": r["task_number"], "task_source": "own", "task_type": r["task_type"],
            "work_type_in_task": r["work_type"], "created_at": r["created_at"],
            "due_date": r["due_date"], "customer": r["customer"],
            "visit_reason": r["note"], "tag": ", ".join(row_tags) if row_tags else None,
            "tags": row_tags, "subscriber_type": r["fl_yul"],
            "grid": r["grid"], "personal_account": r["contract_number"],
            "service_object_type": r["object_type"], "subscriber_name": r["consumer_name"],
            "address": r["address"], "admin_district": r["settlement"] or r["district"],
            "h3_res12": r["h3_res12"], "lat": r["lat"], "lng": r["lng"],
            "meter_model": r["meter_model"], "meter_installation_place": r["meter_installation_place"],
            "meter_serial_number": r["meter_serial"], "violations": None,
            "meter_type": r["meter_model"], "has_current_transformer": None,
            "meter_status": r["tu_id"], "executor": executor,
            "assignees": executor_list,
            "executor_organization": "РЛЭ", "co_executor": r.get("last_co_executor"),
            "task_report": report_short,
            "done_day": r.get("last_done_day"), "reestr_number": r.get("reestr_number"),
            "reestr_date": r.get("reestr_date"), "status": r["status"],
            "contract_status": None, "norm": r.get("last_norm"),
            "nedopusk_count": r.get("nedopusk_count") or 0,
            "work_type_options": report_work_type_options,
            "executor_options": executors,
            "co_executor_required": report_short in COEXECUTOR_REQUIRED_WORKS,
        })
    return Response(content=json.dumps({
        "rows": out,
        "ids": matching_ids,
        "total": total,
        "page": page,
        "page_size": page_size,
        "my_dept": user.dept,
        "executor_details": executor_details,
        "reassign_departments": sorted(
            d for d in FULL_DEPT.values() if d != (user.dept or "")
        ),
        "filter_options": {
            "work_types": work_types,
            "statuses": statuses,
            "executors": executors,
            "districts": districts,
            "departments": departments,
            "tags": sorted(tags),
        },
    }, ensure_ascii=False),
                    media_type="application/json")


@get("/owntask/execution/report-25", guards=[require_auth])
async def api_own_report_25(request: Request, db_session: AsyncSession) -> Response:
    """Кнопка «25»: MytraGo + РКС за текущий месяц по дату выгрузки."""
    user = await _require_admin(request, db_session)
    if getattr(user, "effective_role", None) != "администратор":
        raise NotAuthorizedException()

    today = date.today()
    date_from = today.replace(day=1)
    async with sand_session_factory() as sand_session:
        rows = await fetch_report_rows(sand_session, date_from, today)

    output = await asyncio.to_thread(build_report_xlsx, rows)
    filename = report_filename(date_from, today)
    return Response(
        content=output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@get("/owntask/execution/reestr-list", guards=[require_auth])
async def api_own_reestr_list(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_admin(request, db_session)
    where = ["reestr_number IS NOT NULL", "TRIM(reestr_number) <> ''", "reestr_number <> 'Отклонён'"]
    params: dict = {}
    role = getattr(user, "effective_role", None)
    if role not in ADMIN_ROLES:
        if not getattr(user, "dept", None):
            where.append("1=0")
        else:
            where.append("TRIM(department) LIKE :dept_prefix")
            params["dept_prefix"] = f"{_dept_key(user.dept).capitalize()}%"
    async with sand_session_factory() as sand_session:
        rows = (await sand_session.execute(text(
            "SELECT reestr_number, MIN(work_type) AS work_type, MIN(customer) AS customer, "
            "MIN(assignee) AS assignee, MIN(reestr_date) AS reestr_date, COUNT(*) AS count "
            f"FROM owntask WHERE {' AND '.join(where)} GROUP BY reestr_number "
            "ORDER BY CAST(substr(reestr_number, 1, instr(reestr_number, '-') - 1) AS INTEGER), "
            "reestr_number"), params)).mappings().all()
    reestrs = sorted([r["reestr_number"] for r in rows], key=reestr_sort_key)
    meta = {
        r["reestr_number"]: {
            "task_report": r["work_type"],
            "customer": r["customer"],
            "assignee": r["assignee"],
            "reestr_date": r["reestr_date"],
            "count": r["count"],
        }
        for r in rows
    }
    return Response(content=json.dumps({"reestrs": reestrs, "meta": meta}, ensure_ascii=False),
                    media_type="application/json")


@get("/owntask/execution/download-reestr/{reestr_number:str}", guards=[require_auth])
async def api_own_download_reestr(request: Request, db_session: AsyncSession,
                                  reestr_number: str) -> Response:
    user = await _require_admin(request, db_session)
    role = getattr(user, "effective_role", None)
    scope_where = ""
    params: dict = {"rn": reestr_number}
    if role not in ADMIN_ROLES:
        if not getattr(user, "dept", None):
            scope_where = " AND 1=0"
        else:
            scope_where = " AND TRIM(department) LIKE :dept_prefix"
            params["dept_prefix"] = f"{_dept_key(user.dept).capitalize()}%"
    async with sand_session_factory() as sand_session:
        header = (await sand_session.execute(text(
            "SELECT MIN(reestr_date) AS reestr_date, MIN(work_type) AS task_report, "
            "MIN(customer) AS customer, MIN(grid) AS grid, MIN(department) AS department "
            f"FROM owntask WHERE reestr_number = :rn{scope_where}"), params)).mappings().first()
        rows = (await sand_session.execute(text(
            "SELECT task_number, contract_number AS personal_account, "
            "COALESCE(NULLIF(settlement, ''), district) AS municipal_district, address, "
            "(SELECT r.done_day FROM rks_mobile_reports r WHERE r.task_number = owntask.task_number "
            " ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1) AS done_day "
            f"FROM owntask WHERE reestr_number = :rn{scope_where} ORDER BY task_number"), params)).mappings().all()
        chief = None
        dept = header.get("department") if header else None
        if dept:
            async with async_session_factory() as main_session:
                chief = (await main_session.execute(text(
                    "SELECT full_name FROM users WHERE dept = :dept "
                    "AND position = 'Начальник отделения' LIMIT 1"), {"dept": dept})).scalar()
    if not header or not rows:
        return Response(content=json.dumps({"error": "Реестр не найден"}, ensure_ascii=False),
                        media_type="application/json", status_code=404)
    output = await asyncio.to_thread(
        build_registry_xlsx, [dict(r) for r in rows], chief or (user.full_name if user else ""),
        header["reestr_date"], reestr_number, header["customer"] or "", header["grid"] or "",
        header["task_report"] or "",
    )
    filename = f"Реестр_{reestr_number}.xlsx"
    return Response(content=output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


@get("/owntask/execution/vedomost", guards=[require_auth])
async def api_own_vedomost(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_admin(request, db_session)
    executor = (request.query_params.get("executor") or "").strip()
    if not executor:
        return Response(content=json.dumps({"error": "Не выбран исполнитель"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    where = [
        "status IN (:s1, :s2, :s3)",
        "EXISTS (SELECT 1 FROM owntask_assignees a WHERE a.task_number = owntask.task_number "
        "AND a.assignee = :executor)",
    ]
    params: dict = {"s1": "Назначено", "s2": "Доставлено на МП", "s3": "В работе",
                    "executor": executor}
    role = getattr(user, "effective_role", None)
    if role not in ADMIN_ROLES:
        if not getattr(user, "dept", None):
            where.append("1=0")
        else:
            where.append("TRIM(department) LIKE :dept_prefix")
            params["dept_prefix"] = f"{_dept_key(user.dept).capitalize()}%"
    async with sand_session_factory() as sand_session:
        await _ensure_own_assignees(sand_session)
        rows = (await sand_session.execute(text(
            "SELECT task_number, customer, task_type, work_type, due_date, contract_number, "
            "address, consumer_name, object_type FROM owntask WHERE "
            + " AND ".join(where)
            + " ORDER BY COALESCE(address, '') COLLATE NOCASE, task_number"), params)).mappings().all()
    output = await asyncio.to_thread(build_vedomost_xlsx, [dict(r) for r in rows], executor)
    filename = f"Ведомость_{executor}.xlsx"
    return Response(content=output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


@get("/owntask/options", guards=[require_auth])
async def api_own_options(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_admin(request, db_session)
    executors = await _executor_options(db_session, user)
    return Response(content=json.dumps({
        "customers": ["РЛЭ"],
        "subdivisions": {},
        "work_types": [{"short": "Проверка", "title": "Проверка", "customer": "РЛЭ"}],
        "assignment_types": {},
        "executors": executors,
    }, ensure_ascii=False), media_type="application/json")


async def _visible_numbers(sand_session, user, task_numbers: list[str]) -> list[str]:
    if not task_numbers:
        return []
    names = ", ".join(f":t{i}" for i in range(len(task_numbers)))
    rows = (await sand_session.execute(text(
        f"SELECT task_number, department, settlement, district FROM owntask "
        f"WHERE task_number IN ({names})"),
        {f"t{i}": tn for i, tn in enumerate(task_numbers)})).mappings().all()
    return [r["task_number"] for r in rows if _task_visible(user, r)]


@patch("/owntask/execution", guards=[require_auth])
async def api_own_update(request: Request, db_session: AsyncSession,
                         data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    user = await _require_admin(request, db_session)
    task_number = (data.get("task_number") or "").strip()
    if not task_number:
        return Response(content=json.dumps({"error": "Не указан номер задания"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    async with sand_session_factory() as sand_session:
        row = (await sand_session.execute(text(
            "SELECT task_number, department, settlement, district FROM owntask WHERE task_number = :tn"),
            {"tn": task_number})).mappings().first()
        if row is None or not _task_visible(user, row):
            raise NotAuthorizedException()

    sets = []
    params: dict = {"tn": task_number}
    new_executor: str | None = None
    status_override: str | None = None
    if "executor" in data:
        new_executor = (data.get("executor") or "").strip() or None
        sets.append("assignee = NULL")
        status_override = "Назначено" if new_executor else "Создано"
    if data.get("task_report"):
        sets.append("work_type = :work_type")
        params["work_type"] = data["task_report"]
    if "due_date" in data:
        sets.append("due_date = :due_date")
        params["due_date"] = data.get("due_date") or None
    if "done_day" in data:
        done = (data.get("done_day") or "").strip()
        if done:
            status_override = "Выполнено"
        elif status_override is None:
            status_override = "Создано"
    if status_override is not None:
        sets.append("status = " + _own_status_after_report_sql(status_override))
    if not sets:
        return Response(content=json.dumps({"success": True, "status": "Создано"}, ensure_ascii=False),
                        media_type="application/json")

    sets.append("updated_at = datetime('now')")
    async with sand_session_factory() as sand_session:
        await sand_session.execute(text(
            f"UPDATE owntask SET {', '.join(sets)} WHERE task_number = :tn"), params)
        if "executor" in data:
            await _set_own_assignees(sand_session, task_number, [new_executor] if new_executor else [])
        await sand_session.commit()
        status = (await sand_session.execute(text(
            "SELECT status FROM owntask WHERE task_number = :tn"), {"tn": task_number})).scalar()
    return Response(content=json.dumps({"success": True, "status": status}, ensure_ascii=False),
                    media_type="application/json")


@patch("/owntask/task-report", guards=[require_auth])
async def api_own_task_report(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    user = await _require_admin(request, db_session)
    if user.effective_role not in ("администратор", "специалист", "менеджер"):
        return Response(content=json.dumps({"error": "Нет прав"}, ensure_ascii=False),
                        media_type="application/json", status_code=403)

    task_number = (data.get("task_number") or "").strip()
    task_report = (data.get("task_report") or "").strip()
    if not task_number:
        return Response(content=json.dumps({"error": "Не указан номер задания"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    if not task_report:
        return Response(content=json.dumps({"error": "Не указан вид работ"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    is_no_execution = task_report == NO_EXECUTION
    norm = None
    if not is_no_execution:
        norm = await report_norm_for_work(db_session, task_report)
        if norm is None:
            return Response(content=json.dumps(
                {"error": "Вид работ не найден в work_catalog для РЛЭ"}, ensure_ascii=False),
                media_type="application/json", status_code=400)

    required = False if is_no_execution else task_report in COEXECUTOR_REQUIRED_WORKS
    async with sand_session_factory() as sand_session:
        task_row = (await sand_session.execute(text(
            "SELECT task_number, department, settlement, district, work_type, task_type, phase "
            "FROM owntask WHERE task_number = :tn"), {"tn": task_number})).mappings().first()
        if task_row is None or not _task_visible(user, task_row):
            raise NotAuthorizedException()
        report_row = (await sand_session.execute(text(
            "SELECT rowid, co_executor, task_report, norm, network_object_type "
            "FROM rks_mobile_reports WHERE task_number = :tn "
            "ORDER BY submitted_at DESC, rowid DESC LIMIT 1"),
            {"tn": task_number})).mappings().first()
        if report_row is None:
            return Response(content=json.dumps(
                {"error": "По заданию ещё нет отчёта"}, ensure_ascii=False),
                media_type="application/json", status_code=400)

        if is_no_execution:
            current_short = normalize_report_work_type(
                report_row["task_report"], task_row["work_type"], task_row["task_type"],
                task_row["phase"], report_row["network_object_type"],
            )
            norm = await report_norm_for_no_execution(db_session, current_short, report_row["norm"])

        co_executor = report_row["co_executor"] if required else None
        await sand_session.execute(text(
            "UPDATE rks_mobile_reports SET task_report = :tr, norm = :norm, co_executor = :co "
            "WHERE rowid = :rid"),
            {"tr": task_report, "norm": norm, "co": co_executor, "rid": report_row["rowid"]})
        if is_no_execution:
            await sand_session.execute(text(
                "UPDATE owntask SET reestr_number = NULL, reestr_date = NULL, report = NULL "
                "WHERE task_number = :tn"), {"tn": task_number})
        await sand_session.commit()

    return Response(content=json.dumps(
        {"success": True, "task_report": task_report, "norm": norm,
         "co_executor_required": required}, ensure_ascii=False),
        media_type="application/json")


@post("/owntask/execution/assign", guards=[require_auth])
async def api_own_bulk_assign(request: Request, db_session: AsyncSession,
                              data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    user = await _require_admin(request, db_session)
    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    executors = [str(e).strip() for e in data.get("executors", []) if e]
    if not executors:
        single = (data.get("executor") or "").strip()
        if single:
            executors = [single]
    if not task_numbers or not executors:
        return Response(content=json.dumps({"error": "Не выбраны строки или исполнители"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        await _ensure_own_assignees(sand_session)
        allowed = await _visible_numbers(sand_session, user, task_numbers)
        if len(allowed) != len(task_numbers):
            raise NotAuthorizedException()
        names = ", ".join(f":t{i}" for i in range(len(allowed)))
        params = {f"t{i}": tn for i, tn in enumerate(allowed)}
        for task_number in allowed:
            await _set_own_assignees(sand_session, task_number, executors)
        result = await sand_session.execute(text(
            f"UPDATE owntask SET assignee = NULL, status = {_own_status_after_report_sql('Назначено')}, "
            f"updated_at = datetime('now') WHERE task_number IN ({names})"), params)
        await sand_session.commit()
    return Response(content=json.dumps({"success": True, "updated": result.rowcount}, ensure_ascii=False),
                    media_type="application/json")


@get("/owntask/tags", guards=[require_auth])
async def api_own_tags(request: Request, db_session: AsyncSession) -> Response:
    await _require_admin(request, db_session)
    user = await get_current_user(request, db_session)
    dept = (user.dept if user else None) or "Отдел организации"
    async with sand_session_factory() as sand_session:
        await sand_session.execute(text(
            "INSERT OR IGNORE INTO own_tag (department, tag, created_at) "
            "VALUES (:dept, 'Неопрос', datetime('now'))"), {"dept": dept})
        rows = (await sand_session.execute(text(
            "SELECT tag FROM own_tag WHERE department = :dept ORDER BY tag"), {"dept": dept})).all()
        await sand_session.commit()
    return Response(content=json.dumps({"tags": [r[0] for r in rows]}, ensure_ascii=False),
                    media_type="application/json")


@post("/owntask/tags", guards=[require_auth])
async def api_own_add_tag(request: Request, db_session: AsyncSession,
                          data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    await _require_admin(request, db_session)
    user = await get_current_user(request, db_session)
    dept = (user.dept if user else None) or "Отдел организации"
    tag = (data.get("tag") or "").strip()
    if not tag:
        return Response(content=json.dumps({"error": "Пустой тег"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    if len(tag) > 7:
        return Response(content=json.dumps({"error": "Тег не длиннее 7 символов"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        await sand_session.execute(text(
            "INSERT OR IGNORE INTO own_tag (department, tag, created_at) "
            "VALUES (:dept, :tag, datetime('now'))"), {"dept": dept, "tag": tag})
        await sand_session.commit()
    return Response(content=json.dumps({"success": True, "tag": tag, "department": dept}, ensure_ascii=False),
                    media_type="application/json")


@post("/owntask/execution/tag", guards=[require_auth])
async def api_own_tag_tasks(request: Request, db_session: AsyncSession,
                            data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    user = await _require_admin(request, db_session)
    dept = (user.dept if user else None) or "Отдел организации"
    tag = (data.get("tag") or "").strip()
    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    if not tag or len(tag) > 7:
        return Response(content=json.dumps({"error": "Тег должен быть от 1 до 7 символов"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    if not task_numbers:
        return Response(content=json.dumps({"error": "Не выбраны задания"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        allowed = await _visible_numbers(sand_session, user, task_numbers)
        if len(allowed) != len(task_numbers):
            raise NotAuthorizedException()
        await sand_session.execute(text(
            "INSERT OR IGNORE INTO own_tag (department, tag, created_at) "
            "VALUES (:dept, :tag, datetime('now'))"), {"dept": dept, "tag": tag})
        names = ", ".join(f":t{i}" for i in range(len(allowed)))
        rows = (await sand_session.execute(text(
            f"SELECT id, tag FROM owntask WHERE task_number IN ({names})"),
            {f"t{i}": tn for i, tn in enumerate(allowed)})).all()
        updated = 0
        for row_id, raw in rows:
            try:
                tags = json.loads(raw) if raw else []
                if not isinstance(tags, list):
                    tags = [str(tags)]
            except Exception:
                tags = [x.strip() for x in str(raw or "").split(",") if x.strip()]
            tags = [str(t).strip() for t in tags if str(t).strip()]
            if tag not in tags:
                tags.append(tag)
            await sand_session.execute(text(
                "UPDATE owntask SET tag=:tag, updated_at=datetime('now') WHERE id=:id"),
                {"tag": json.dumps(tags, ensure_ascii=False), "id": row_id})
            updated += 1
        await sand_session.commit()
    return Response(content=json.dumps({"success": True, "updated": updated}, ensure_ascii=False),
                    media_type="application/json")


@post("/owntask/execution/rollback", guards=[require_auth])
async def api_own_rollback(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    """Откат выполненного/отправленного MytraGo-задания в «Создано»."""
    user = await _require_admin(request, db_session)
    task_number = str(data.get("task_number") or "").strip()
    if not task_number:
        return Response(content=json.dumps({"error": "Не указан номер задания"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        await _ensure_own_assignees(sand_session)
        if await _visible_numbers(sand_session, user, [task_number]) != [task_number]:
            raise NotAuthorizedException()
        try:
            result = await rollback_completed_task(sand_session, "owntask", task_number)
        except LookupError as exc:
            return Response(content=json.dumps({"error": str(exc)}, ensure_ascii=False),
                            media_type="application/json", status_code=404)
        except ValueError as exc:
            return Response(content=json.dumps({"error": str(exc)}, ensure_ascii=False),
                            media_type="application/json", status_code=409)
    return Response(content=json.dumps(result, ensure_ascii=False),
                    media_type="application/json")


@post("/owntask/execution/recall", guards=[require_auth])
async def api_own_recall(request: Request, db_session: AsyncSession,
                         data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    user = await _require_admin(request, db_session)
    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    if not task_numbers:
        return Response(content=json.dumps({"error": "Не выбраны задания"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        await _ensure_own_assignees(sand_session)
        allowed = await _visible_numbers(sand_session, user, task_numbers)
        if len(allowed) != len(task_numbers):
            raise NotAuthorizedException()
        names = ", ".join(f":t{i}" for i in range(len(allowed)))
        params = {f"t{i}": tn for i, tn in enumerate(allowed)}
        status_rows = (await sand_session.execute(text(
            f"SELECT task_number, status, reestr_number FROM owntask WHERE task_number IN ({names})"),
            params)).mappings().all()
        status_by_number = {r["task_number"]: (r["status"] or "") for r in status_rows}
        reestr_by_number = {r["task_number"]: r["reestr_number"] for r in status_rows}
        reported = {r[0] for r in (await sand_session.execute(text(
            f"SELECT task_number FROM rks_mobile_reports WHERE task_number IN ({names})"), params)).all()}
        blocked = [tn for tn in allowed if tn not in status_by_number or reestr_by_number.get(tn)]
        if blocked:
            return Response(content=json.dumps({
                "error": "Нельзя отозвать: задание уже в реестре или не найдено",
                "blocked": blocked,
            }, ensure_ascii=False), media_type="application/json", status_code=409)
        # Снимаем всех исполнителей сразу; отчёт (если уже есть) не теряем —
        # сохраняем статус задания, иначе возвращаем в «Создано».
        updated = 0
        for tn in allowed:
            new_status = status_by_number.get(tn) if tn in reported else "Создано"
            result = await sand_session.execute(text(
                "UPDATE owntask SET assignee = NULL, status = :st, updated_at = datetime('now') "
                "WHERE task_number = :tn"), {"st": new_status, "tn": tn})
            updated += result.rowcount or 0
        await sand_session.execute(text(
            f"DELETE FROM owntask_assignees WHERE task_number IN ({names})"), params)
        await sand_session.commit()
    return Response(content=json.dumps({"success": True, "updated": updated}, ensure_ascii=False),
                    media_type="application/json")


@post("/owntask/execution/department", guards=[require_auth])
async def api_own_reassign(request: Request, db_session: AsyncSession,
                           data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    """Перепривязка принадлежности выбранных заданий к другому отделению."""
    user = await _require_admin(request, db_session)
    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    department = (data.get("department") or "").strip()
    if not task_numbers or not department:
        return Response(content=json.dumps({"error": "task_numbers и department обязательны"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    if user.dept and department == user.dept:
        return Response(content=json.dumps({"error": "Нельзя перепривязать в своё отделение"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    reverse = {v: k for k, v in FULL_DEPT.items()}
    short = reverse.get(department)
    if not short:
        return Response(content=json.dumps({"error": "Неизвестное отделение"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        allowed = await _visible_numbers(sand_session, user, task_numbers)
        if len(allowed) != len(task_numbers):
            raise NotAuthorizedException()
        names = ", ".join(f":t{i}" for i in range(len(allowed)))
        params = {f"t{i}": tn for i, tn in enumerate(allowed)}
        params["dept"] = department
        params["short"] = short
        result = await sand_session.execute(text(
            f"UPDATE owntask SET department = :dept, zone_dept = :short, zone_source = 'manual', "
            f"updated_at = datetime('now') WHERE task_number IN ({names})"), params)
        await sand_session.commit()
    return Response(content=json.dumps({"success": True, "updated": result.rowcount}, ensure_ascii=False),
                    media_type="application/json")


@post("/owntask/execution/reestr", guards=[require_auth])
async def api_own_reestr(request: Request, db_session: AsyncSession,
                         data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    """Реестр по выбранным заданиям в статусе «Выполнено» (как «Реестры — Обзор»)."""
    user = await _require_admin(request, db_session)
    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    if not task_numbers:
        return Response(content=json.dumps({"error": "Не выбраны строки"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    reestr_date = datetime.now().strftime("%Y-%m-%d")
    async with sand_session_factory() as sand_session:
        cols = {r[1] for r in (await sand_session.execute(text(
            "PRAGMA table_info('owntask')"))).all()}
        if 'reestr_number' not in cols:
            await sand_session.execute(text("ALTER TABLE owntask ADD COLUMN reestr_number TEXT"))
        if 'reestr_date' not in cols:
            await sand_session.execute(text("ALTER TABLE owntask ADD COLUMN reestr_date TEXT"))
        allowed = await _visible_numbers(sand_session, user, task_numbers)
        if len(allowed) != len(task_numbers):
            raise NotAuthorizedException()
        names = ", ".join(f":t{i}" for i in range(len(allowed)))
        params = {f"t{i}": tn for i, tn in enumerate(allowed)}
        await _ensure_own_assignees(sand_session)
        rows = (await sand_session.execute(text(
            f"SELECT task_number, department, work_type, grid, assignee, reestr_number, status, duplicate_of "
            f"FROM owntask WHERE task_number IN ({names})"), params)).mappings().all()
        eligible = [
            r for r in rows
            if r["status"] == 'Выполнено' and not r["reestr_number"]
            and not (r["duplicate_of"] or "").strip()
        ]
        skipped = len(rows) - len(eligible)
        assignee_rows = (await sand_session.execute(text(
            f"SELECT task_number, assignee FROM owntask_assignees WHERE task_number IN ({names}) "
            "ORDER BY assigned_at, assignee"), params)).mappings().all()
        assignees_by_task: dict[str, list[str]] = {}
        for a in assignee_rows:
            assignees_by_task.setdefault(a["task_number"], []).append(a["assignee"])
        user_locales: dict[str, str] = {}
        if eligible:
            async with async_session_factory() as main_session:
                user_rows = (await main_session.execute(text(
                    "SELECT full_name, locale FROM users"))).mappings().all()
                user_locales = {r["full_name"]: (r["locale"] or "") for r in user_rows}
        groups: dict = {}
        for r in eligible:
            tn = r["task_number"]
            locale = ""
            for name in assignees_by_task.get(tn, []):
                locale = user_locales.get(name, "")
                if locale:
                    break
            key = (r["department"] or "", r["work_type"] or "", r["grid"] or "", locale)
            groups.setdefault(key, []).append(r)
        existing = (await sand_session.execute(text(
            "SELECT reestr_number FROM owntask WHERE reestr_number IS NOT NULL "
            "AND reestr_number != 'Отклонён'"))).all()
        existing_numbers = [n[0] for n in existing]
        seq_by_code: dict[str, int] = {}
        reestrs = []
        for (dept, work_type, grid, locale), group in groups.items():
            tns = [r["task_number"] for r in group]
            code = reestr_code(dept, locale)
            if code not in seq_by_code:
                seq_by_code[code] = max_reestr_seq(existing_numbers, code)
            seq_by_code[code] += 1
            rn = f"М{seq_by_code[code]}-{code}"
            tn_names = ", ".join(f":rn{i}" for i in range(len(tns)))
            tn_params = {f"rn{i}": tn for i, tn in enumerate(tns)}
            await sand_session.execute(text(
                f"UPDATE owntask SET reestr_number = :rn, reestr_date = :rd, "
                f"status = 'Отправлено', updated_at = datetime('now') "
                f"WHERE task_number IN ({tn_names})"),
                {"rn": rn, "rd": reestr_date, **tn_params})
            reestrs.append({"name": f"{dept or '-'} / {grid or '-'} / {work_type or 'Без категории'}",
                            "reestr_number": rn, "count": len(tns)})
        await sand_session.commit()
    return Response(content=json.dumps(
        {"success": True, "reestrs": reestrs, "skipped": skipped, "reestr_date": reestr_date},
        ensure_ascii=False), media_type="application/json")


@post("/owntask/execution/reestr/reset", guards=[require_auth])
async def api_own_reestr_reset(request: Request, db_session: AsyncSession,
                                data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    user = await _require_admin(request, db_session)
    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    if not task_numbers:
        return Response(content=json.dumps({"error": "Не выбраны строки"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        allowed = await _visible_numbers(sand_session, user, task_numbers)
        if len(allowed) != len(task_numbers):
            raise NotAuthorizedException()
        names = ", ".join(f":r{i}" for i in range(len(allowed)))
        params = {f"r{i}": tn for i, tn in enumerate(allowed)}
        result = await sand_session.execute(text(
            f"UPDATE owntask SET reestr_number = NULL, reestr_date = NULL, "
            f"status = 'Выполнено', updated_at = datetime('now') "
            f"WHERE task_number IN ({names})"), params)
        await sand_session.commit()
    return Response(content=json.dumps({"success": True, "cleared": result.rowcount}, ensure_ascii=False),
                    media_type="application/json")


@get("/owntask/inbound/status", guards=[require_auth])
async def api_inbound_status(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_admin(request, db_session)
    if user.effective_role not in ADMIN_ROLES:
        raise NotAuthorizedException()
    return Response(content=json.dumps(inbound_status(), ensure_ascii=False),
                    media_type="application/json")


@get("/owntask/inbound/options", guards=[require_auth])
async def api_inbound_options(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_admin(request, db_session)
    if user.effective_role not in ADMIN_ROLES:
        raise NotAuthorizedException()
    return Response(content=json.dumps(inbound_upload_options(), ensure_ascii=False),
                    media_type="application/json")


@post("/owntask/inbound/upload", guards=[require_auth])
async def api_inbound_upload(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_admin(request, db_session)
    if user.effective_role not in ADMIN_ROLES:
        raise NotAuthorizedException()
    form = await request.form()
    file = form.get("file")
    if file is None or isinstance(file, str):
        return Response(content=json.dumps({"error": "Файл не приложен"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    filename = getattr(file, "filename", "") or "upload.xlsx"
    if not filename.lower().endswith(".xlsx"):
        return Response(content=json.dumps({"error": "Нужен файл .xlsx"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    try:
        file_bytes = await file.read()
        result = await asyncio.to_thread(
            inbound_upload_batch,
            file_bytes,
            filename,
            task_type=str(form.get("task_type") or ""),
            fl_yul=str(form.get("fl_yul") or ""),
            work_type=str(form.get("work_type") or ""),
            grid=str(form.get("grid") or ""),
            basis=str(form.get("basis") or ""),
            due_date=str(form.get("due_date") or ""),
        )
    except ValueError as e:
        return Response(content=json.dumps({"error": str(e)}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    except Exception as e:
        return Response(content=json.dumps({"error": str(e)}, ensure_ascii=False),
                        media_type="application/json", status_code=500)
    return Response(content=json.dumps(result, ensure_ascii=False),
                    media_type="application/json")


@post("/owntask/inbound/import", guards=[require_auth])
async def api_inbound_import(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_admin(request, db_session)
    if user.effective_role not in ADMIN_ROLES:
        raise NotAuthorizedException()
    try:
        return Response(content=json.dumps({'success': True, **inbound_import()}, ensure_ascii=False),
                        media_type="application/json")
    except Exception as e:
        return Response(content=json.dumps({'success': False, 'error': str(e)}, ensure_ascii=False),
                        media_type="application/json", status_code=500)


@post("/owntask/inbound/sync", guards=[require_auth])
async def api_inbound_sync(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_admin(request, db_session)
    if user.effective_role not in ADMIN_ROLES:
        raise NotAuthorizedException()
    try:
        return Response(content=json.dumps({'success': True, **inbound_sync()}, ensure_ascii=False),
                        media_type="application/json")
    except Exception as e:
        return Response(content=json.dumps({'success': False, 'error': str(e)}, ensure_ascii=False),
                        media_type="application/json", status_code=500)


own_task_router = Router("/api", route_handlers=[
    api_own_execution, api_own_report_25, api_own_reestr_list, api_own_download_reestr, api_own_vedomost,
    api_own_options, api_own_update, api_own_task_report, api_own_bulk_assign,
    api_own_tags, api_own_add_tag, api_own_tag_tasks, api_own_recall, api_own_rollback,
    api_own_reassign, api_own_reestr, api_own_reestr_reset,
    api_inbound_status, api_inbound_options, api_inbound_upload, api_inbound_import, api_inbound_sync,
])
