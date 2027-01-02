"""РКС — эксперимент: загрузка РКС.xlsx + РКС УЛР.xlsx, накопление потребителей/заданий (sand.db)."""
import asyncio
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from litestar import Router
from litestar.connection import Request
from litestar.exceptions import NotAuthorizedException
from litestar.enums import RequestEncodingType
from litestar.handlers import delete, get, patch, post, put
from litestar.params import Body
from litestar.response import Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from data.config import async_session_factory, sand_session_factory
from deps import get_current_user, require_auth
from services.rks import (COEXECUTOR_REQUIRED_WORKS, NO_EXECUTION, PHOTOS_DIR, STATUS_ASSIGNED,
                          STATUS_CREATED, STATUS_DONE, STATUS_SENT, WORK_TYPES, ingest_rks,
                          normalize_report_work_type, parse_rks, parse_rks_ulr,
                          report_norm_for_no_execution, report_norm_for_work,
                          report_work_options)
from services.assignees import resolve_device_user_names
from services.rks_uploads import RKS_OBJECT_TYPE, ensure_rks_upload_schema
from services.rks_slots import (
    available_slots,
    planned_end,
    parse_planned_at,
    slot_available,
    slot_hours,
    task_assignees,
    validate_slot,
)
from services.print_forms import build_registry_xlsx
from services.reestr import max_reestr_seq, reestr_code, reestr_sort_key
from services.task_rollback import delete_rks_task, rollback_completed_task

ADMIN_ROLES = ("администратор", "специалист")
SCHEDULE_ROLES = ("администратор", "специалист")
_TIME_SLOT_LOCK = asyncio.Lock()
# Работники (оператор/работник) этих отделений тоже видят раздел РКС.
RKS_WORKER_DEPTS = ("Всеволожское отделение", "Сертоловское отделение")
RKS_EXTERNAL_ROLE = "заказчик"


async def _require_rks_viewer(request: Request, db_session: AsyncSession):
    """Чтение раздела РКС: внутренние роли + внешняя роль РКС."""
    user = await get_current_user(request, db_session)
    if not user:
        raise NotAuthorizedException()
    if user.effective_role in ADMIN_ROLES or user.effective_role == RKS_EXTERNAL_ROLE:
        return user
    if user.effective_role in ("оператор", "работник", "менеджер") and user.dept in RKS_WORKER_DEPTS:
        return user
    raise NotAuthorizedException()


async def _external_rks_task_allowed(user, task_number: str, sand_session) -> bool:
    if not user or user.effective_role != RKS_EXTERNAL_ROLE:
        return True
    await ensure_rks_upload_schema(sand_session)
    row = (await sand_session.execute(text(
        "SELECT 1 FROM rks_task t LEFT JOIN rks_upload u ON u.id = t.upload_id "
        "WHERE t.task_number = :tn AND (t.customer = 'РКС' OR u.customer = 'РКС' OR u.created_by = :uid) "
        "LIMIT 1"),
        {"tn": task_number, "uid": user.id})).scalar()
    return bool(row)


async def _require_admin(request: Request, db_session: AsyncSession) -> None:
    user = await get_current_user(request, db_session)
    if not user:
        raise NotAuthorizedException()
    if user.effective_role in ADMIN_ROLES:
        return
    # Работники (оператор/работник/менеджер) Всеволожского и Сертоловского отделений.
    if user.effective_role in ("оператор", "работник", "менеджер") and user.dept in RKS_WORKER_DEPTS:
        return
    raise NotAuthorizedException()


async def _require_schedule_editor(request: Request, db_session: AsyncSession):
    user = await get_current_user(request, db_session)
    if not user or user.effective_role not in SCHEDULE_ROLES:
        raise NotAuthorizedException()
    return user


async def _executor_options(db_session: AsyncSession) -> list[str]:
    rows = await db_session.execute(text(
        "SELECT full_name FROM users WHERE position IN "
        "('Инженер 1 категории','Инженер 2 категории','Контролёр') "
        "AND dept IN ('Всеволожское отделение', 'Сертоловское отделение') ORDER BY full_name"))
    return [r[0] for r in rows]


@post("/rks/upload", guards=[require_auth])
async def api_rks_upload(request: Request, db_session: AsyncSession) -> Response:
    await _require_admin(request, db_session)

    form = await request.form()
    file = form.get("file")
    ulr_file = form.get("ulr_file")
    task_type = (str(form.get("task_type") or "")).strip() or None

    filename = getattr(file, "filename", "") or ""
    if not filename.lower().endswith(".xlsx"):
        return Response(content=json.dumps({"error": "Нужен файл заданий РКС (.xlsx)"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    content = await file.read()
    rows = parse_rks(content)
    if not rows:
        return Response(content=json.dumps({"error": "В файле РКС нет строк"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    ulr_rows = []
    if ulr_file is not None:
        ulr_rows = parse_rks_ulr(await ulr_file.read())

    now = datetime.now()
    async with sand_session_factory() as sand_session:
        stats = await ingest_rks(sand_session, rows, ulr_rows, filename, now, task_type)

        # Маппинг РКС УЛР перезаписываем при каждой загрузке (актуальный срез).
        if ulr_rows:
            await sand_session.execute(text("DELETE FROM rks_ulr_ref"))
            for r in ulr_rows:
                await sand_session.execute(text(
                    "INSERT INTO rks_ulr_ref (energy_object_code, work_date, address, loaded_at) "
                    "VALUES (:energy_object_code, :work_date, :address, :loaded_at)"),
                    {"energy_object_code": r["energy_object_code"], "work_date": r["work_date"],
                     "address": r["address"], "loaded_at": now.strftime("%Y-%m-%d %H:%M:%S")})

        await sand_session.commit()

    return Response(content=json.dumps({"success": True, "stats": stats, "total": len(rows)},
                                       ensure_ascii=False),
                    media_type="application/json")


@get("/rks/summary", guards=[require_auth])
async def api_rks_summary(request: Request, db_session: AsyncSession) -> Response:
    await _require_admin(request, db_session)
    async with sand_session_factory() as sand_session:
        result = (await sand_session.execute(text(
            "SELECT (SELECT COUNT(*) FROM rks_consumer), "
            "(SELECT COUNT(*) FROM rks_consumer_point), "
            "(SELECT COUNT(*) FROM rks_task), "
            "(SELECT COUNT(*) FROM rks_task WHERE work_date IS NOT NULL), "
            "(SELECT COUNT(*) FROM rks_ulr_ref)"))).first()
    return Response(content=json.dumps({
        "consumers": result[0], "points": result[1], "tasks": result[2],
        "matched": result[3], "ulr_ref": result[4]}, ensure_ascii=False),
        media_type="application/json")


@get("/rks/consumers", guards=[require_auth])
async def api_rks_consumers(request: Request, db_session: AsyncSession,
                            limit: int = 100, offset: int = 0) -> Response:
    await _require_admin(request, db_session)
    async with sand_session_factory() as sand_session:
        total = (await sand_session.execute(text("SELECT COUNT(*) FROM rks_consumer"))).scalar()
        result = await sand_session.execute(text(
            "SELECT c.*, (SELECT COUNT(*) FROM rks_consumer_point p WHERE p.consumer_id = c.id) AS points_count "
            "FROM rks_consumer c ORDER BY c.id LIMIT :limit OFFSET :offset"),
            {"limit": limit, "offset": offset})
        consumers = [dict(r._mapping) for r in result]
    return Response(content=json.dumps({"total": total, "items": consumers}, ensure_ascii=False),
                    media_type="application/json")


@get("/rks/tasks", guards=[require_auth])
async def api_rks_tasks(request: Request, db_session: AsyncSession,
                        limit: int = 100, offset: int = 0) -> Response:
    await _require_admin(request, db_session)
    async with sand_session_factory() as sand_session:
        total = (await sand_session.execute(text("SELECT COUNT(*) FROM rks_task"))).scalar()
        result = await sand_session.execute(text(
            "SELECT t.*, p.address, p.meter_serial, p.meter_model, p.phase, c.contract_number, c.consumer_name, c.department, c.fl_yul, c.phone "
            "FROM rks_task t "
            "LEFT JOIN rks_consumer_point p ON p.id = t.point_id "
            "LEFT JOIN rks_consumer c ON c.id = p.consumer_id "
            "ORDER BY t.id LIMIT :limit OFFSET :offset"),
            {"limit": limit, "offset": offset})
        tasks = [dict(r._mapping) for r in result]
    return Response(content=json.dumps({"total": total, "items": tasks}, ensure_ascii=False),
                    media_type="application/json")


def _parse_task_tags(raw) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(tag).strip() for tag in raw if str(tag).strip()]
    try:
        tags = json.loads(raw)
        if isinstance(tags, list):
            return [str(tag).strip() for tag in tags if str(tag).strip()]
        return [str(tags)] if str(tags).strip() else []
    except Exception:
        return [tag.strip() for tag in str(raw).split(",") if tag.strip()]


def _compute_status(executor, done_day, work_type, co_executor, co_required, reestr_number) -> str:
    if reestr_number:
        return STATUS_SENT
    if executor and done_day and work_type and (not co_required or co_executor):
        return STATUS_DONE
    if executor:
        return STATUS_ASSIGNED
    return STATUS_CREATED


async def _set_assignees(sand_session, task_number: str, executors: list[str]) -> None:
    """Переписывает набор исполнителей задания; assignee = первый (для совместимости)."""
    await sand_session.execute(text(
        "DELETE FROM rks_task_assignees WHERE task_number = :tn"), {"tn": task_number})
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for e in executors:
        await sand_session.execute(text(
            "INSERT OR IGNORE INTO rks_task_assignees (task_number, assignee, assigned_at) "
            "VALUES (:tn, :e, :ts)"), {"tn": task_number, "e": e, "ts": now})
    primary = executors[0] if executors else None
    await sand_session.execute(text(
        "UPDATE rks_task SET assignee = :e WHERE task_number = :tn"),
        {"e": primary, "tn": task_number})


@get("/rks/execution", guards=[require_auth])
async def api_rks_execution(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_rks_viewer(request, db_session)

    executor_options = await _executor_options(db_session)
    work_type_options = await report_work_options(db_session)
    reestr_filter = (request.query_params.get("reestr") or "").strip()
    where_parts: list[str] = []
    query_params: dict = {}
    if reestr_filter:
        where_parts.append("t.reestr_number = :reestr")
        query_params["reestr"] = reestr_filter
    if user.effective_role == RKS_EXTERNAL_ROLE:
        # Заказчик РКС видит задания РКС, даже если загрузку сделал администратор.
        where_parts.append("(t.customer = 'РКС' OR u.customer = 'РКС' OR u.created_by = :rks_uid)")
        query_params["rks_uid"] = user.id
    where_sql = (" WHERE " + " AND ".join(where_parts)) if where_parts else ""

    async with sand_session_factory() as sand_session:
        await ensure_rks_upload_schema(sand_session)
        result = await sand_session.execute(text(
            "SELECT t.*, p.address, p.admin_district, p.object_type, p.apartment, p.meter_serial, p.meter_model, p.phase, p.h3_res12, p.lat, p.lng, "
            "c.contract_number, c.energy_object_code, c.consumer_name, c.fl_yul, c.department, c.phone, "
            "u.request_number, u.created_at AS upload_created_at, "
            "(SELECT r.done_day FROM rks_mobile_reports r WHERE r.task_number = t.task_number "
            " ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1) AS last_done_day, "
            "(SELECT r.norm FROM rks_mobile_reports r WHERE r.task_number = t.task_number "
            " ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1) AS last_norm, "
            "(SELECT r.mpi FROM rks_mobile_reports r WHERE r.task_number = t.task_number "
            " ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1) AS last_mpi, "
            "(SELECT r.task_report FROM rks_mobile_reports r WHERE r.task_number = t.task_number "
            " ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1) AS last_task_report, "
            "(SELECT r.network_object_type FROM rks_mobile_reports r WHERE r.task_number = t.task_number "
            " ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1) AS last_network_object_type, "
            "(SELECT r.co_executor FROM rks_mobile_reports r WHERE r.task_number = t.task_number "
            " ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1) AS last_co_executor, "
            "(SELECT r.device_id FROM rks_mobile_reports r WHERE r.task_number = t.task_number "
            " ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1) AS last_device_id, "
            "(SELECT COUNT(*) FROM rks_mobile_reports r WHERE r.task_number = t.task_number "
            " AND r.result = 'недопуск') AS nedopusk_count "
            "FROM rks_task t "
            "JOIN rks_consumer_point p ON p.id = t.point_id "
            "JOIN rks_consumer c ON c.id = p.consumer_id "
            "LEFT JOIN rks_upload u ON u.id = t.upload_id" + where_sql + " ORDER BY t.id"),
            query_params)
        task_rows = result.mappings().all()
        completed_device_ids = {
            r["last_device_id"] for r in task_rows
            if r["status"] in (STATUS_DONE, STATUS_SENT) and r.get("last_device_id")
        }
        device_user_names = await resolve_device_user_names(
            sand_session, db_session, completed_device_ids
        )
        assignees_rows = (await sand_session.execute(text(
            "SELECT task_number, assignee FROM rks_task_assignees ORDER BY id"))).mappings().all()
        assignees_map: dict = {}
        for a in assignees_rows:
            assignees_map.setdefault(a["task_number"], []).append(a["assignee"])
        rows = []
        for r in task_rows:
            executor_list = assignees_map.get(r["task_number"], [])
            executor = r["assignee"]
            if r["status"] in (STATUS_DONE, STATUS_SENT):
                winner = device_user_names.get(r.get("last_device_id"))
                if winner:
                    executor_list = [winner]
                elif executor_list:
                    executor_list = executor_list[:1]
                executor = executor_list[0] if executor_list else r["assignee"]
            row_tags = _parse_task_tags(r["tag"] if "tag" in r else None)
            report_short = (
                normalize_report_work_type(
                    r["last_task_report"], r["work_type"], r["task_type"], r["phase"],
                    r["last_network_object_type"],
                )
                if r["status"] in (STATUS_DONE, STATUS_SENT) else None
            )
            co_executor = r["co_executor"] or r.get("last_co_executor")
            rows.append({
                "task_number": r["task_number"], "task_source": "rks", "task_type": r["task_type"],
                "work_type_in_task": r["work_type"], "created_at": r["created_at"],
                "task_text": r["task_text"] if "task_text" in r else None,
                "planned_at": r["planned_at"] if "planned_at" in r else None,
                "planned_end": planned_end(r["planned_at"] if "planned_at" in r else None, r["work_type"]),
                "due_date": r["due_date"], "customer": r["customer"] or "РЛЭ",
                "visit_reason": r["letter_number"], "request_number": r["request_number"],
                "upload_id": r["upload_id"] if "upload_id" in r else None,
                "upload_created_at": r["upload_created_at"],
                "subscriber_type": r["fl_yul"],
                "grid": r["grid"] or ("СЭС" if not r["upload_id"] else None),
                "personal_account": r["energy_object_code"] or r["contract_number"],
                "service_object_type": RKS_OBJECT_TYPE,
                "apartment": None,
                "subscriber_name": r["consumer_name"], "phone": r["phone"],
                "address": r["address"], "admin_district": r["admin_district"], "h3_res12": r["h3_res12"], "lat": r["lat"], "lng": r["lng"],
                "meter_model": r["meter_model"],
                "meter_installation_place": None, "meter_serial_number": r["meter_serial"],
                "violations": r["violations"], "meter_type": r["phase"],
                "has_current_transformer": None, "meter_status": None,
                "executor": executor, "assignees": executor_list,
                "executor_organization": r["executor_organization"],
                "co_executor": co_executor,
                "task_report": report_short,
                "done_day": r["work_date"] or r["last_done_day"], "reestr_number": r["reestr_number"],
                "status": r["status"], "contract_status": None,
                "norm": None if user.effective_role == RKS_EXTERNAL_ROLE else r["last_norm"],
                "mpi": r["last_mpi"],
                "nedopusk_count": r["nedopusk_count"] or 0,
                "tag": ", ".join(row_tags) if row_tags else None,
                "tags": row_tags,
                "work_type_options": work_type_options,
                "executor_options": executor_options,
                "co_executor_required": report_short in COEXECUTOR_REQUIRED_WORKS,
            })

    return Response(content=json.dumps({"rows": rows}, ensure_ascii=False),
                    media_type="application/json")


@get("/rks/reestr-list", guards=[require_auth])
async def api_rks_reestr_list(request: Request, db_session: AsyncSession) -> Response:
    await _require_admin(request, db_session)
    async with sand_session_factory() as sand_session:
        rows = (await sand_session.execute(text(
            "SELECT reestr_number, MIN(work_type) AS work_type, MIN(assignee) AS assignee, "
            "MIN(reestr_date) AS reestr_date, COUNT(*) AS count "
            "FROM rks_task WHERE reestr_number IS NOT NULL AND TRIM(reestr_number) <> '' "
            "AND reestr_number <> 'Отклонён' GROUP BY reestr_number "
            "ORDER BY CAST(substr(reestr_number, 1, instr(reestr_number, '-') - 1) AS INTEGER), "
            "reestr_number"))).mappings().all()
    reestrs = sorted([r["reestr_number"] for r in rows], key=reestr_sort_key)
    meta = {
        r["reestr_number"]: {
            "task_report": r["work_type"],
            "customer": "РЛЭ",
            "assignee": r["assignee"],
            "reestr_date": r["reestr_date"],
            "count": r["count"],
        }
        for r in rows
    }
    return Response(content=json.dumps({"reestrs": reestrs, "meta": meta}, ensure_ascii=False),
                    media_type="application/json")


@get("/rks/download-reestr/{reestr_number:str}", guards=[require_auth])
async def api_rks_download_reestr(request: Request, db_session: AsyncSession,
                                  reestr_number: str) -> Response:
    await _require_admin(request, db_session)
    user = await get_current_user(request, db_session)
    async with sand_session_factory() as sand_session:
        header = (await sand_session.execute(text(
            "SELECT MIN(reestr_date) AS reestr_date, MIN(work_type) AS work_type "
            "FROM rks_task WHERE reestr_number = :rn"), {"rn": reestr_number})).mappings().first()
        rows = (await sand_session.execute(text(
            "SELECT t.task_number, "
            "COALESCE(c.energy_object_code, c.contract_number) AS personal_account, "
            "p.admin_district AS municipal_district, p.address, "
            "COALESCE(t.work_date, (SELECT r.done_day FROM rks_mobile_reports r "
            " WHERE r.task_number = t.task_number "
            " ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1)) AS done_day "
            "FROM rks_task t "
            "JOIN rks_consumer_point p ON p.id = t.point_id "
            "JOIN rks_consumer c ON c.id = p.consumer_id "
            "WHERE t.reestr_number = :rn ORDER BY t.task_number"), {"rn": reestr_number})).mappings().all()
        chief = None
        dept = getattr(user, "dept", None)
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
        header["reestr_date"], reestr_number, "РЛЭ", "СЭС", header["work_type"] or "",
    )
    filename = f"Реестр_{reestr_number}.xlsx"
    return Response(content=output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


@post("/rks/execution/rollback", guards=[require_auth])
async def api_rks_rollback(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    """Откат выполненного/отправленного РКС-задания в «Создано»."""
    user = await _require_rks_viewer(request, db_session)
    task_number = str(data.get("task_number") or "").strip()
    if not task_number:
        return Response(content=json.dumps({"error": "Не указан номер задания"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        if not await _external_rks_task_allowed(user, task_number, sand_session):
            return Response(content=json.dumps({"error": "Задание не найдено"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)
        try:
            result = await rollback_completed_task(sand_session, "rks_task", task_number)
        except LookupError as exc:
            return Response(content=json.dumps({"error": str(exc)}, ensure_ascii=False),
                            media_type="application/json", status_code=404)
        except ValueError as exc:
            return Response(content=json.dumps({"error": str(exc)}, ensure_ascii=False),
                            media_type="application/json", status_code=409)
    return Response(content=json.dumps(result, ensure_ascii=False),
                    media_type="application/json")


@delete("/rks/tasks/{task_number:str}", guards=[require_auth], status_code=200)
async def api_rks_delete_task(
    request: Request, task_number: str, db_session: AsyncSession,
) -> Response:
    """Полное удаление РКС-задания — только администратор."""
    user = await get_current_user(request, db_session)
    if not user:
        raise NotAuthorizedException()
    if user.effective_role != "администратор":
        return Response(content=json.dumps({"error": "Нет прав"}, ensure_ascii=False),
                        media_type="application/json", status_code=403)
    async with sand_session_factory() as sand_session:
        try:
            result = await delete_rks_task(sand_session, task_number)
        except LookupError as exc:
            return Response(content=json.dumps({"error": str(exc)}, ensure_ascii=False),
                            media_type="application/json", status_code=404)
        except ValueError as exc:
            return Response(content=json.dumps({"error": str(exc)}, ensure_ascii=False),
                            media_type="application/json", status_code=400)
        await sand_session.commit()

    base = Path(PHOTOS_DIR).resolve()
    for raw in result.pop("photo_paths", []):
        try:
            photo = (base / raw).resolve()
            photo.relative_to(base)
            if photo.is_file():
                photo.unlink()
        except (OSError, ValueError):
            continue
    return Response(content=json.dumps(result, ensure_ascii=False),
                    media_type="application/json")


@get("/rks/tasks/{task_number:str}/report", guards=[require_auth])
async def api_rks_task_report_get(request: Request, task_number: str,
                                  db_session: AsyncSession) -> Response:
    user = await get_current_user(request, db_session)
    async with sand_session_factory() as sand_session:
        if not await _external_rks_task_allowed(user, task_number, sand_session):
            return Response(content=json.dumps({"error": "Задание не найдено"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)
        row = (await sand_session.execute(text(
            "SELECT * FROM rks_mobile_reports WHERE task_number = :tn "
            "ORDER BY submitted_at DESC, rowid DESC LIMIT 1"), {"tn": task_number})).mappings().first()
    if not row:
        return Response(content=json.dumps({"report": None}, ensure_ascii=False),
                        media_type="application/json")
    report = {}
    for key, value in dict(row).items():
        report[key] = value.isoformat() if hasattr(value, "isoformat") else value
    if user and user.effective_role == RKS_EXTERNAL_ROLE:
        report.pop("norm", None)
    return Response(content=json.dumps({"report": report}, ensure_ascii=False),
                    media_type="application/json")


@get("/rks/tasks/{task_number:str}/photos", guards=[require_auth])
async def api_rks_task_photos(request: Request, task_number: str,
                              db_session: AsyncSession) -> Response:
    user = await get_current_user(request, db_session)
    async with sand_session_factory() as sand_session:
        if not await _external_rks_task_allowed(user, task_number, sand_session):
            return Response(content=json.dumps({"error": "Задание не найдено"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)
        cols = {r[1] for r in (await sand_session.execute(text(
            "PRAGMA table_info('rks_mobile_photos')"))).all()}
        if 'caption' not in cols:
            await sand_session.execute(text("ALTER TABLE rks_mobile_photos ADD COLUMN caption TEXT"))
            await sand_session.commit()
        rows = (await sand_session.execute(text(
            "SELECT id, photo_type, caption, width, height, created_at, sha256 "
            "FROM rks_mobile_photos WHERE task_number = :tn ORDER BY id"), {"tn": task_number})).mappings().all()
    photos = []
    for r in rows:
        photos.append({
            "id": r["id"], "photo_type": r["photo_type"], "caption": r["caption"], "width": r["width"],
            "height": r["height"], "created_at": r["created_at"],
            "url": f"/api/rks/photos/{r['id']}",
        })
    return Response(content=json.dumps({"photos": photos}, ensure_ascii=False),
                    media_type="application/json")


@get("/rks/photos/{photo_id:int}", guards=[require_auth])
async def api_rks_photo(request: Request, photo_id: int,
                        db_session: AsyncSession) -> Response:
    user = await get_current_user(request, db_session)
    async with sand_session_factory() as sand_session:
        row = (await sand_session.execute(text(
            "SELECT path, task_number FROM rks_mobile_photos WHERE id = :id"),
            {"id": photo_id})).mappings().first()
        if row and not await _external_rks_task_allowed(user, row["task_number"], sand_session):
            return Response(content=b"", media_type="image/jpeg", status_code=404)
    if not row or not row["path"]:
        return Response(content=b"", media_type="image/jpeg", status_code=404)
    base = Path(PHOTOS_DIR).resolve()
    path = (base / row["path"]).resolve()
    try:
        path.relative_to(base)
    except ValueError:
        return Response(content=b"", media_type="image/jpeg", status_code=404)
    if not path.is_file():
        return Response(content=b"", media_type="image/jpeg", status_code=404)
    media = "image/avif" if path.suffix.lower() == ".avif" else ("image/webp" if path.suffix.lower() == ".webp" else "image/jpeg")
    return Response(content=path.read_bytes(), media_type=media)


@patch("/rks/execution", guards=[require_auth])
async def api_rks_update_execution(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_admin(request, db_session)

    task_number = (data.get("task_number") or "").strip()
    if not task_number:
        return Response(content=json.dumps({"error": "Не указан номер задания"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    async with sand_session_factory() as sand_session:
        cur = (await sand_session.execute(text(
            "SELECT assignee, co_executor, work_type, work_date, violations, reestr_number "
            "FROM rks_task WHERE task_number = :tn"), {"tn": task_number})).mappings().first()
        if cur is None:
            return Response(content=json.dumps({"error": "Задание не найдено"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)

        executor = data.get("executor") if data.get("executor") is not None else cur["assignee"]
        co_executor = data.get("co_executor") if data.get("co_executor") is not None else cur["co_executor"]
        work_type = data.get("task_report") if data.get("task_report") is not None else cur["work_type"]
        done_day = data.get("done_day") if data.get("done_day") is not None else cur["work_date"]
        violations = data.get("violations") if data.get("violations") is not None else cur["violations"]

        status = _compute_status(executor, done_day, work_type, co_executor, False, cur["reestr_number"])

        await sand_session.execute(text(
            "UPDATE rks_task SET assignee = :executor, co_executor = :co_executor, "
            "work_type = :work_type, work_date = :done_day, violations = :violations, status = :status "
            "WHERE task_number = :tn"),
            {"executor": executor, "co_executor": co_executor, "work_type": work_type,
             "done_day": done_day, "violations": violations, "status": status, "tn": task_number})

        # Синхронизируем набор исполнителей (одиночное назначение через дропдаун).
        if data.get("executor") is not None:
            await _set_assignees(sand_session, task_number, [executor] if executor else [])

        await sand_session.commit()

    return Response(content=json.dumps({"success": True, "status": status}, ensure_ascii=False),
                    media_type="application/json")


@get("/rks/execution/time-slots", guards=[require_auth])
async def api_rks_time_slots(
    request: Request,
    db_session: AsyncSession,
) -> Response:
    await _require_schedule_editor(request, db_session)

    task_number = (request.query_params.get("task_number") or "").strip()
    date_str = (request.query_params.get("date") or "").strip()
    explicit = [
        name.strip()
        for name in (request.query_params.get("executors") or "").split(",")
        if name.strip()
    ]
    if not task_number or not date_str:
        return Response(content=json.dumps({"error": "Нужны task_number и date"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        return Response(content=json.dumps({"error": "Дата должна быть ГГГГ-ММ-ДД"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    async with sand_session_factory() as sand_session:
        await ensure_rks_upload_schema(sand_session)
        task = (await sand_session.execute(text(
            "SELECT task_number, assignee, work_type, planned_at, status "
            "FROM rks_task WHERE task_number = :tn"),
            {"tn": task_number})).mappings().first()
        if task is None:
            return Response(content=json.dumps({"error": "Задание не найдено"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)
        names = await task_assignees(sand_session, task_number, task["assignee"])
        if task["status"] == STATUS_CREATED and explicit:
            names = list(dict.fromkeys(explicit))
        slots = await available_slots(
            sand_session,
            date_str=date_str,
            work_type=task["work_type"],
            assignees=names,
            exclude_task_number=task_number,
        )

    return Response(content=json.dumps({
        "task_number": task["task_number"],
        "date": date_str,
        "work_type": task["work_type"],
        "duration_hours": slot_hours(task["work_type"]),
        "assignees": names,
        "planned_at": task["planned_at"],
        "planned_end": planned_end(task["planned_at"], task["work_type"]),
        "slots": slots,
    }, ensure_ascii=False), media_type="application/json")


@patch("/rks/execution/time", guards=[require_auth])
async def api_rks_set_planned_time(
    request: Request,
    db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_schedule_editor(request, db_session)

    task_number = (data.get("task_number") or "").strip()
    planned = data.get("planned_at")
    executors_provided = data.get("executors") is not None
    executors: list[str] = []
    if executors_provided:
        raw_executors = data.get("executors")
        if not isinstance(raw_executors, list):
            return Response(content=json.dumps({"error": "executors должен быть списком"},
                                               ensure_ascii=False), media_type="application/json",
                            status_code=400)
        executors = list(dict.fromkeys(
            str(name).strip() for name in raw_executors if str(name or "").strip()
        ))
    if not task_number:
        return Response(content=json.dumps({"error": "Не указан номер задания"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    async with sand_session_factory() as sand_session:
        await ensure_rks_upload_schema(sand_session)
        task = (await sand_session.execute(text(
            "SELECT task_number, assignee, work_type, planned_at, status, work_date, "
            "co_executor, reestr_number FROM rks_task WHERE task_number = :tn"),
            {"tn": task_number})).mappings().first()
        if task is None:
            return Response(content=json.dumps({"error": "Задание не найдено"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)

        if executors_provided:
            if task["status"] != STATUS_CREATED:
                return Response(content=json.dumps({
                    "error": "Исполнителя можно назначить только для задания в статусе «Создано»",
                }, ensure_ascii=False), media_type="application/json", status_code=400)
            if not executors:
                return Response(content=json.dumps({"error": "Выберите исполнителя"},
                                                   ensure_ascii=False), media_type="application/json",
                                status_code=400)
            allowed = set(await _executor_options(db_session))
            unknown = [name for name in executors if name not in allowed]
            if unknown:
                return Response(content=json.dumps({"error": "Неизвестный исполнитель: " + ", ".join(unknown)},
                                                   ensure_ascii=False), media_type="application/json",
                                status_code=400)

        if planned is None or str(planned).strip() == "":
            async with _TIME_SLOT_LOCK:
                if executors_provided:
                    await _set_assignees(sand_session, task_number, executors)
                    status = _compute_status(
                        executors[0], task["work_date"], task["work_type"],
                        task["co_executor"], False, task["reestr_number"],
                    )
                    await sand_session.execute(text(
                        "UPDATE rks_task SET planned_at = NULL, status = :status WHERE task_number = :tn"),
                        {"status": status, "tn": task_number})
                else:
                    await sand_session.execute(text(
                        "UPDATE rks_task SET planned_at = NULL WHERE task_number = :tn"), {"tn": task_number})
                await sand_session.commit()
            return Response(content=json.dumps({"success": True, "planned_at": None, "planned_end": None},
                                               ensure_ascii=False), media_type="application/json")

        try:
            dt = parse_planned_at(str(planned))
            validate_slot(dt, task["work_type"])
        except ValueError as exc:
            return Response(content=json.dumps({"error": str(exc)}, ensure_ascii=False),
                            media_type="application/json", status_code=400)

        names = executors if executors_provided else await task_assignees(
            sand_session, task_number, task["assignee"])
        if not names:
            return Response(content=json.dumps({"error": "Сначала назначьте исполнителя"}, ensure_ascii=False),
                            media_type="application/json", status_code=400)

        planned_at = dt.strftime("%Y-%m-%d %H:%M")
        async with _TIME_SLOT_LOCK:
            ok = await slot_available(
                sand_session,
                date_str=dt.strftime("%Y-%m-%d"),
                start_time=dt.strftime("%H:%M"),
                work_type=task["work_type"],
                assignees=names,
                exclude_task_number=task_number,
            )
            if not ok:
                return Response(content=json.dumps({
                    "error": "В этом часу у исполнителя уже 2 назначения",
                }, ensure_ascii=False), media_type="application/json", status_code=409)
            if executors_provided:
                await _set_assignees(sand_session, task_number, executors)
                status = _compute_status(
                    executors[0], task["work_date"], task["work_type"],
                    task["co_executor"], False, task["reestr_number"],
                )
                await sand_session.execute(text(
                    "UPDATE rks_task SET planned_at = :planned_at, status = :status WHERE task_number = :tn"),
                    {"planned_at": planned_at, "status": status, "tn": task_number})
            else:
                await sand_session.execute(text(
                    "UPDATE rks_task SET planned_at = :planned_at WHERE task_number = :tn"),
                    {"planned_at": planned_at, "tn": task_number})
            await sand_session.commit()

    return Response(content=json.dumps({
        "success": True,
        "planned_at": planned_at,
        "planned_end": planned_end(planned_at, task["work_type"]),
    }, ensure_ascii=False), media_type="application/json")


@get("/rks/execution/executor-shortlist", guards=[require_auth])
async def api_rks_executor_shortlist(
    request: Request,
    db_session: AsyncSession,
) -> Response:
    await _require_schedule_editor(request, db_session)
    available = await _executor_options(db_session)
    async with sand_session_factory() as sand_session:
        await ensure_rks_upload_schema(sand_session)
        selected = (await sand_session.execute(text(
            "SELECT assignee FROM rks_duty_executors ORDER BY sort_order, assignee"))).scalars().all()
    allowed = set(available)
    return Response(content=json.dumps({
        "assignees": [name for name in selected if name in allowed],
        "available": available,
    }, ensure_ascii=False), media_type="application/json")


@put("/rks/execution/executor-shortlist", guards=[require_auth])
async def api_rks_save_executor_shortlist(
    request: Request,
    db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_schedule_editor(request, db_session)
    raw = data.get("assignees")
    if not isinstance(raw, list):
        return Response(content=json.dumps({"error": "assignees должен быть списком"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    names = list(dict.fromkeys(str(name).strip() for name in raw if str(name or "").strip()))
    if not names:
        return Response(content=json.dumps({"error": "Выберите хотя бы одного исполнителя"},
                                           ensure_ascii=False), media_type="application/json",
                        status_code=400)
    allowed = set(await _executor_options(db_session))
    unknown = [name for name in names if name not in allowed]
    if unknown:
        return Response(content=json.dumps({"error": "Неизвестный исполнитель: " + ", ".join(unknown)},
                                           ensure_ascii=False), media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        await ensure_rks_upload_schema(sand_session)
        await sand_session.execute(text("DELETE FROM rks_duty_executors"))
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for index, name in enumerate(names):
            await sand_session.execute(text(
                "INSERT INTO rks_duty_executors (assignee, sort_order, updated_at) "
                "VALUES (:name, :order, :ts)"),
                {"name": name, "order": index, "ts": now})
        await sand_session.commit()
    return Response(content=json.dumps({"success": True, "assignees": names}, ensure_ascii=False),
                    media_type="application/json")


@get("/rks/options", guards=[require_auth])
async def api_rks_options(request: Request, db_session: AsyncSession) -> Response:
    await _require_rks_viewer(request, db_session)
    work_types = [{"short": w, "title": w, "customer": None} for w in WORK_TYPES]
    return Response(content=json.dumps(
        {"customers": ["РКС", "РЛЭ"], "subdivisions": {}, "work_types": work_types, "assignment_types": {}},
        ensure_ascii=False), media_type="application/json")


@post("/rks/reestr", guards=[require_auth])
async def api_rks_reestr(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_admin(request, db_session)

    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    if not task_numbers:
        return Response(content=json.dumps({"error": "Не выбраны строки"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    reestr_date = datetime.now().strftime("%Y-%m-%d")

    async with sand_session_factory() as sand_session:
        names = ", ".join(f":tn{i}" for i in range(len(task_numbers)))
        params = {f"tn{i}": tn for i, tn in enumerate(task_numbers)}
        result = await sand_session.execute(text(
            f"SELECT task_number, work_type, assignee, reestr_number, status, duplicate_of FROM rks_task "
            f"WHERE task_number IN ({names})"), params)
        rows = [dict(r._mapping) for r in result]

    eligible = [
        r for r in rows
        if r.get("status") == STATUS_DONE and not r.get("reestr_number")
        and not (r.get("duplicate_of") or "").strip()
    ]
    skipped = len(rows) - len(eligible)

    groups: dict = {}
    for r in eligible:
        key = (r.get("assignee") or "", r.get("work_type") or "")
        groups.setdefault(key, []).append(r)

    users: dict = {}
    if groups:
        async with async_session_factory() as main_session:
            user_rows = (await main_session.execute(text(
                "SELECT full_name, dept, locale FROM users"))).mappings().all()
            users = {r["full_name"]: (r["dept"], r["locale"]) for r in user_rows}

    reestrs = []
    async with sand_session_factory() as sand_session:
        existing = (await sand_session.execute(text(
            "SELECT reestr_number FROM rks_task WHERE reestr_number IS NOT NULL "
            "AND reestr_number != 'Отклонён'"))).fetchall()
        existing_numbers = [n[0] for n in existing]
        seq_by_code: dict[str, int] = {}
        for (assignee, work_type), group in groups.items():
            tns = [r["task_number"] for r in group]
            dept, locale = users.get(assignee, ("", ""))
            code = reestr_code(dept, locale)
            if code not in seq_by_code:
                seq_by_code[code] = max_reestr_seq(existing_numbers, code)
            seq_by_code[code] += 1
            rn = f"М{seq_by_code[code]}-{code}"
            display = f"{assignee or '-'} / {work_type or 'Без категории'}"
            tn_names = ", ".join(f":rn{i}" for i in range(len(tns)))
            tn_params = {f"rn{i}": tn for i, tn in enumerate(tns)}
            await sand_session.execute(text(
                f"UPDATE rks_task SET reestr_number = :rn, reestr_date = :rd, status = :st "
                f"WHERE task_number IN ({tn_names})"),
                {"rn": rn, "rd": reestr_date, "st": STATUS_SENT, **tn_params})
            reestrs.append({"name": display, "reestr_number": rn, "count": len(tns)})
        await sand_session.commit()

    return Response(content=json.dumps(
        {"success": True, "reestrs": reestrs, "skipped": skipped, "reestr_date": reestr_date},
        ensure_ascii=False), media_type="application/json")


@post("/rks/reestr/reset", guards=[require_auth])
async def api_rks_reestr_reset(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_admin(request, db_session)

    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    if not task_numbers:
        return Response(content=json.dumps({"error": "Не выбраны строки"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    async with sand_session_factory() as sand_session:
        names = ", ".join(f":r{i}" for i in range(len(task_numbers)))
        params = {f"r{i}": tn for i, tn in enumerate(task_numbers)}
        result = await sand_session.execute(text(
            f"UPDATE rks_task SET reestr_number = NULL, reestr_date = NULL, status = :st "
            f"WHERE task_number IN ({names})"), {"st": STATUS_DONE, **params})
        await sand_session.commit()

    return Response(content=json.dumps({"success": True, "cleared": result.rowcount}, ensure_ascii=False),
                    media_type="application/json")


@patch("/rks/task-report", guards=[require_auth])
async def api_rks_task_report(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    user = await get_current_user(request, db_session)
    if not user or user.effective_role not in ("администратор", "специалист", "менеджер"):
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
            "SELECT t.co_executor, t.work_type, t.task_type, p.phase "
            "FROM rks_task t JOIN rks_consumer_point p ON p.id = t.point_id "
            "WHERE t.task_number = :tn"),
            {"tn": task_number})).mappings().first()
        report_row = (await sand_session.execute(text(
            "SELECT rowid, co_executor, task_report, norm, network_object_type "
            "FROM rks_mobile_reports WHERE task_number = :tn "
            "ORDER BY submitted_at DESC, rowid DESC LIMIT 1"),
            {"tn": task_number})).mappings().first()
        if task_row is None:
            return Response(content=json.dumps({"error": "Задание не найдено"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)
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

        co_executor = (task_row["co_executor"] or report_row["co_executor"]) if required else None
        await sand_session.execute(text(
            "UPDATE rks_mobile_reports SET task_report = :tr, norm = :norm, co_executor = :co "
            "WHERE rowid = :rid"),
            {"tr": task_report, "norm": norm, "co": co_executor, "rid": report_row["rowid"]})
        await sand_session.execute(text(
            "UPDATE rks_task SET co_executor = :co, reestr_number = NULL, reestr_date = NULL, "
            "report = NULL WHERE task_number = :tn" if is_no_execution else
            "UPDATE rks_task SET co_executor = :co WHERE task_number = :tn"),
            {"co": co_executor, "tn": task_number})
        await sand_session.commit()

    return Response(content=json.dumps(
        {"success": True, "task_report": task_report, "norm": norm,
         "co_executor_required": required}, ensure_ascii=False),
        media_type="application/json")


@post("/rks/due-date", guards=[require_auth])
async def api_rks_change_due_date(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_admin(request, db_session)

    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    due_date = (data.get("due_date") or "").strip()
    if not task_numbers:
        return Response(content=json.dumps({"error": "Не выбраны строки"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    if not due_date:
        return Response(content=json.dumps({"error": "Не указана дата"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    async with sand_session_factory() as sand_session:
        names = ", ".join(f":d{i}" for i in range(len(task_numbers)))
        params = {f"d{i}": tn for i, tn in enumerate(task_numbers)}
        result = await sand_session.execute(text(
            f"UPDATE rks_task SET due_date = :dd WHERE task_number IN ({names})"),
            {"dd": due_date, **params})
        await sand_session.commit()

    return Response(content=json.dumps({"success": True, "updated": result.rowcount}, ensure_ascii=False),
                    media_type="application/json")


@get("/rks/object-points", guards=[require_auth])
async def api_rks_object_points(request: Request, db_session: AsyncSession, task_number: str = "") -> Response:
    await _require_admin(request, db_session)

    async with sand_session_factory() as sand_session:
        task = (await sand_session.execute(text(
            "SELECT point_id FROM rks_task WHERE task_number = :tn"), {"tn": task_number})).mappings().first()
        if task is None:
            return Response(content=json.dumps({"error": "Задание не найдено"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)
        point = (await sand_session.execute(text(
            "SELECT consumer_id FROM rks_consumer_point WHERE id = :pid"), {"pid": task["point_id"]})).mappings().first()
        if point is None:
            return Response(content=json.dumps({"error": "Точка не найдена"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)
        points = (await sand_session.execute(text(
            "SELECT p.id, p.meter_serial, p.address, "
            "(SELECT t.task_number FROM rks_task t WHERE t.point_id = p.id AND t.status IN (:st1, :st2) LIMIT 1) AS active_task "
            "FROM rks_consumer_point p WHERE p.consumer_id = :cid ORDER BY p.id"),
            {"cid": point["consumer_id"], "st1": STATUS_CREATED, "st2": STATUS_ASSIGNED})).mappings().all()

    items = [{"tu_id": str(p["id"]), "tu_number": p["meter_serial"] or p["address"] or f"точка {p['id']}",
              "active_task": p["active_task"]} for p in points]
    return Response(content=json.dumps({"points": items}, ensure_ascii=False),
                    media_type="application/json")


@post("/rks/add-point", guards=[require_auth])
async def api_rks_add_point(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_admin(request, db_session)

    task_number = (data.get("task_number") or "").strip()
    tu_id = (data.get("tu_id") or "").strip()
    if not task_number or not tu_id:
        return Response(content=json.dumps({"error": "Не указаны параметры"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    async with sand_session_factory() as sand_session:
        tpl = (await sand_session.execute(text(
            "SELECT * FROM rks_task WHERE task_number = :tn"), {"tn": task_number})).mappings().first()
        if tpl is None:
            return Response(content=json.dumps({"error": "Задание не найдено"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)

        year_suffix = datetime.now().strftime("%y")
        existing = (await sand_session.execute(text(
            "SELECT task_number FROM rks_task WHERE task_number LIKE :p"), {"p": f"%-{year_suffix}"})).fetchall()
        seq = max((int(n[0].split("-")[0]) for n in existing
                   if n[0] and "-" in n[0] and n[0].split("-")[0].isdigit()), default=0) + 1
        new_tn = f"{seq}-{year_suffix}"

        await sand_session.execute(text(
            "INSERT INTO rks_task (point_id, task_number, month, work_type, work_type_raw, note, "
            "letter_number, work_date, match_source, status, created_at, source_file, source_row) "
            "VALUES (:point_id, :task_number, :month, :work_type, :work_type_raw, :note, :letter_number, "
            ":work_date, :match_source, :status, :created_at, :source_file, :source_row)"),
            {"point_id": int(tu_id), "task_number": new_tn, "month": tpl["month"],
             "work_type": tpl["work_type"], "work_type_raw": tpl["work_type_raw"],
             "note": tpl["note"], "letter_number": tpl["letter_number"],
             "work_date": tpl["work_date"], "match_source": tpl["match_source"],
             "status": STATUS_CREATED, "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             "source_file": tpl["source_file"], "source_row": tpl["source_row"]})
        await sand_session.commit()

    return Response(content=json.dumps({"success": True, "task_number": new_tn}, ensure_ascii=False),
                    media_type="application/json")


@post("/rks/remove-control", guards=[require_auth])
async def api_rks_remove_control(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_admin(request, db_session)
    # В РКС нет цикла КРО — заглушка для паритета интерфейса с УЛР.
    return Response(content=json.dumps({"success": True, "deleted": 0}, ensure_ascii=False),
                    media_type="application/json")


@post("/rks/execution/assign", guards=[require_auth])
async def api_rks_bulk_assign(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_admin(request, db_session)

    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    executors = [str(e).strip() for e in data.get("executors", []) if e]
    if not executors:
        single = (data.get("executor") or "").strip()
        if single:
            executors = [single]
    if not task_numbers or not executors:
        return Response(content=json.dumps({"error": "Не выбраны строки или исполнители"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    updated = 0
    async with sand_session_factory() as sand_session:
        for tn in task_numbers:
            cur = (await sand_session.execute(text(
                "SELECT work_date, work_type, co_executor, reestr_number FROM rks_task WHERE task_number = :tn"),
                {"tn": tn})).mappings().first()
            if cur is None:
                continue
            status = _compute_status(executors[0], cur["work_date"], cur["work_type"],
                                     cur["co_executor"], False, cur["reestr_number"])
            await _set_assignees(sand_session, tn, executors)
            await sand_session.execute(text(
                "UPDATE rks_task SET status = :s WHERE task_number = :tn"),
                {"s": status, "tn": tn})
            updated += 1
        await sand_session.commit()

    return Response(content=json.dumps({"success": True, "updated": updated}, ensure_ascii=False),
                    media_type="application/json")


@post("/rks/tag", guards=[require_auth])
async def api_rks_tag(request: Request, db_session: AsyncSession,
                      data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    await _require_admin(request, db_session)
    tag = (data.get("tag") or "").strip()
    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    if not tag or len(tag) > 7:
        return Response(content=json.dumps({"error": "Тег должен быть от 1 до 7 символов"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    if not task_numbers:
        return Response(content=json.dumps({"error": "Не выбраны задания"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        cols = {r[1] for r in (await sand_session.execute(text(
            "PRAGMA table_info('rks_task')"))).all()}
        if 'tag' not in cols:
            await sand_session.execute(text("ALTER TABLE rks_task ADD COLUMN tag TEXT"))
        names = ", ".join(f":t{i}" for i in range(len(task_numbers)))
        params = {f"t{i}": tn for i, tn in enumerate(task_numbers)}
        rows = (await sand_session.execute(text(
            f"SELECT id, tag FROM rks_task WHERE task_number IN ({names})"), params)).all()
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
                "UPDATE rks_task SET tag = :tag WHERE id = :id"),
                {"tag": json.dumps(tags, ensure_ascii=False), "id": row_id})
            updated += 1
        await sand_session.commit()
    return Response(content=json.dumps({"success": True, "updated": updated}, ensure_ascii=False),
                    media_type="application/json")


@post("/rks/recall", guards=[require_auth])
async def api_rks_recall(request: Request, db_session: AsyncSession,
                         data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    await _require_admin(request, db_session)
    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    if not task_numbers:
        return Response(content=json.dumps({"error": "Не выбраны задания"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        names = ", ".join(f":t{i}" for i in range(len(task_numbers)))
        params = {f"t{i}": tn for i, tn in enumerate(task_numbers)}
        status_rows = (await sand_session.execute(text(
            f"SELECT task_number, status, reestr_number FROM rks_task WHERE task_number IN ({names})"),
            params)).mappings().all()
        status_by_number = {r["task_number"]: (r["status"] or "") for r in status_rows}
        reestr_by_number = {r["task_number"]: r["reestr_number"] for r in status_rows}
        reported = {r[0] for r in (await sand_session.execute(text(
            f"SELECT task_number FROM rks_mobile_reports WHERE task_number IN ({names})"), params)).all()}
        blocked = [tn for tn in task_numbers if tn not in status_by_number or reestr_by_number.get(tn)]
        if blocked:
            return Response(content=json.dumps({
                "error": "Нельзя отозвать: задание уже в реестре или не найдено",
                "blocked": blocked,
            }, ensure_ascii=False), media_type="application/json", status_code=409)
        # Отзыв снимает исполнителей у всех заданий сразу. Если по заданию уже
        # есть отчёт, его статус сохраняем; иначе возвращаем в «Создано».
        updated = 0
        for tn in task_numbers:
            new_status = status_by_number.get(tn) if tn in reported else STATUS_CREATED
            result = await sand_session.execute(text(
                "UPDATE rks_task SET assignee = NULL, status = :st WHERE task_number = :tn"),
                {"st": new_status, "tn": tn})
            updated += result.rowcount or 0
        await sand_session.execute(text(
            f"DELETE FROM rks_task_assignees WHERE task_number IN ({names})"), params)
        await sand_session.commit()
    return Response(content=json.dumps({"success": True, "updated": updated}, ensure_ascii=False),
                    media_type="application/json")


rks_router = Router("/api", route_handlers=[
    # Старый 12-колоночный /rks/upload архивирован: заявки идут через /rks/uploads.
    api_rks_summary, api_rks_consumers, api_rks_tasks,
    api_rks_execution, api_rks_update_execution, api_rks_time_slots, api_rks_set_planned_time,
    api_rks_executor_shortlist, api_rks_save_executor_shortlist,
    api_rks_bulk_assign, api_rks_options,
    api_rks_reestr, api_rks_reestr_reset, api_rks_reestr_list, api_rks_download_reestr,
    api_rks_task_report, api_rks_task_report_get,
    api_rks_task_photos, api_rks_photo,
    api_rks_change_due_date, api_rks_object_points, api_rks_add_point,
    api_rks_remove_control, api_rks_tag, api_rks_recall, api_rks_rollback, api_rks_delete_task,
])
