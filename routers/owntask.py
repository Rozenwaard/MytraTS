"""Вкладка «Задания» для owntask (РЛЭ/НлЭС)."""
import json

from litestar import Router
from litestar.connection import Request
from litestar.enums import RequestEncodingType
from litestar.exceptions import NotAuthorizedException
from litestar.handlers import get, patch, post
from litestar.params import Body
from litestar.response import Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from data.config import sand_session_factory
from deps import get_current_user, require_auth
from services.inbound import status as inbound_status, import_new as inbound_import, sync_fields as inbound_sync

ADMIN_ROLES = ("администратор", "специалист")
WORKER_DEPTS = ("Всеволожское отделение", "Сертоловское отделение")


def _dept_key(name: str | None) -> str:
    """Первое слово отделения: «Петродворцовое ОСЭ для БФЛ» → «петродворцовое»."""
    return (name or '').strip().split()[0].lower() if (name or '').strip() else ''


def _task_visible(user, row) -> bool:
    """Зона видимости owntask: админ — всё, менеджер — отделение,
    оператор/работник — отделение + locale."""
    role = getattr(user, 'effective_role', None)
    if role in ADMIN_ROLES:
        return True
    if not getattr(user, 'dept', None):
        return False
    if _dept_key(row['department']) != _dept_key(user.dept):
        return False
    if role in ('оператор', 'работник'):
        locale = (getattr(user, 'locale', None) or '').strip().lower()
        if locale:
            place = f"{row['settlement'] or ''} {row['district'] or ''}".lower()
            if locale not in place:
                return False
    return True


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
    async with sand_session_factory() as sand_session:
        rows = (await sand_session.execute(text(
            "SELECT * FROM owntask ORDER BY id"))).mappings().all()

    work_options = [{"id": None, "short": "Проверка", "needs_co": False}]
    out = []
    for r in rows:
        if not _task_visible(user, r):
            continue
        executor = r["assignee"]
        try:
            tags = json.loads(r["tag"]) if r["tag"] else []
            if not isinstance(tags, list):
                tags = [str(tags)]
        except Exception:
            tags = [x.strip() for x in str(r["tag"] or "").split(",") if x.strip()]
        tags = [str(t).strip() for t in tags if str(t).strip()]
        out.append({
            "task_number": r["task_number"], "task_source": "own", "task_type": r["task_type"],
            "work_type_in_task": r["work_type"], "created_at": r["created_at"],
            "due_date": r["due_date"], "customer": r["customer"],
            "visit_reason": r["note"], "tag": ", ".join(tags) if tags else None,
            "tags": tags, "subscriber_type": r["fl_yul"],
            "grid": r["grid"], "personal_account": r["contract_number"],
            "service_object_type": r["object_type"], "subscriber_name": r["consumer_name"],
            "address": r["address"], "admin_district": r["settlement"] or r["district"],
            "h3_res12": r["h3_res12"], "lat": r["lat"], "lng": r["lng"],
            "meter_model": r["meter_model"], "meter_installation_place": r["meter_installation_place"],
            "meter_serial_number": r["meter_serial"], "violations": None,
            "meter_type": r["meter_model"], "has_current_transformer": None,
            "meter_status": r["tu_id"], "executor": executor,
            "assignees": [executor] if executor else [],
            "executor_organization": "РЛЭ", "co_executor": None,
            "task_report": r["work_type"] if r["status"] in ("Выполнено", "Отправлено") else None,
            "done_day": None, "reestr_number": None, "status": r["status"],
            "contract_status": None, "norm": None,
            "work_type_options": work_options, "executor_options": executors,
            "co_executor_required": False,
        })
    return Response(content=json.dumps({
        "rows": out,
        "my_dept": user.dept,
        "executor_details": executor_details,
    }, ensure_ascii=False),
                    media_type="application/json")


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
    if "executor" in data:
        executor = (data.get("executor") or "").strip() or None
        sets.append("assignee = :assignee")
        sets.append("status = :status")
        params["assignee"] = executor
        params["status"] = "Назначено" if executor else "Создано"
    if data.get("task_report"):
        sets.append("work_type = :work_type")
        params["work_type"] = data["task_report"]
    if "due_date" in data:
        sets.append("due_date = :due_date")
        params["due_date"] = data.get("due_date") or None
    if "done_day" in data:
        done = (data.get("done_day") or "").strip()
        sets.append("status = :done_status")
        params["done_status"] = "Выполнено" if done else "Создано"
    if not sets:
        return Response(content=json.dumps({"success": True, "status": "Создано"}, ensure_ascii=False),
                        media_type="application/json")

    sets.append("updated_at = datetime('now')")
    async with sand_session_factory() as sand_session:
        await sand_session.execute(text(
            f"UPDATE owntask SET {', '.join(sets)} WHERE task_number = :tn"), params)
        await sand_session.commit()
        status = (await sand_session.execute(text(
            "SELECT status FROM owntask WHERE task_number = :tn"), {"tn": task_number})).scalar()
    return Response(content=json.dumps({"success": True, "status": status}, ensure_ascii=False),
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
        allowed = await _visible_numbers(sand_session, user, task_numbers)
        if len(allowed) != len(task_numbers):
            raise NotAuthorizedException()
        names = ", ".join(f":t{i}" for i in range(len(allowed)))
        params = {f"t{i}": tn for i, tn in enumerate(allowed)}
        result = await sand_session.execute(text(
            f"UPDATE owntask SET assignee = :a, status = 'Назначено', updated_at = datetime('now') "
            f"WHERE task_number IN ({names})"), {"a": executors[0], **params})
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


@post("/owntask/execution/recall", guards=[require_auth])
async def api_own_recall(request: Request, db_session: AsyncSession,
                         data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    user = await _require_admin(request, db_session)
    task_numbers = [str(t).strip() for t in data.get("task_numbers", []) if t]
    if not task_numbers:
        return Response(content=json.dumps({"error": "Не выбраны задания"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)
    async with sand_session_factory() as sand_session:
        allowed = await _visible_numbers(sand_session, user, task_numbers)
        if len(allowed) != len(task_numbers):
            raise NotAuthorizedException()
        names = ", ".join(f":t{i}" for i in range(len(allowed)))
        params = {f"t{i}": tn for i, tn in enumerate(allowed)}
        result = await sand_session.execute(text(
            f"UPDATE owntask SET assignee = NULL, status = 'Создано', updated_at = datetime('now') "
            f"WHERE task_number IN ({names})"), params)
        await sand_session.commit()
    return Response(content=json.dumps({"success": True, "updated": result.rowcount}, ensure_ascii=False),
                    media_type="application/json")


@get("/owntask/inbound/status", guards=[require_auth])
async def api_inbound_status(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_admin(request, db_session)
    if user.effective_role not in ADMIN_ROLES:
        raise NotAuthorizedException()
    return Response(content=json.dumps(inbound_status(), ensure_ascii=False),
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
    api_own_execution, api_own_options, api_own_update, api_own_bulk_assign,
    api_own_tags, api_own_add_tag, api_own_tag_tasks, api_own_recall,
    api_inbound_status, api_inbound_import, api_inbound_sync,
])
