import json

from litestar import Router
from litestar.connection import Request
from litestar.enums import RequestEncodingType
from litestar.handlers import get, post
from litestar.params import Body
from litestar.response import Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from data.config import story_session_factory
from deps import get_current_user, require_auth
from sql import build_in_clause

STORY_DISPLAY_COLUMNS = [
    "task_number", "task_source", "task_type", "work_type_in_task", "created_at",
    "address", "municipal_district", "house_type", "personal_account",
    "subscriber_name", "meter_installation_place", "meter_status",
    "violations", "comment", "executor", "executor_organization",
    "visit_reason", "customer", "task_output", "task_report", "task_detail",
    "grid", "done_day", "reestr_number", "reestr_date", "report"
]


@get("/story-afl", guards=[require_auth])
async def api_story_afl(
    request: Request, db_session: AsyncSession,
    page: int = 1, per_page: int = 50, search: str = "",
    period_month: str = "", period_year: str = "", customer: str = "",
    task_report: str = "", task_type: str = "", task_source: str = "", grid: str = "",
    house_type: str = "", municipal_district: str = "",
    meter_installation_place: str = "", executor_organization: str = "",
    executor: str = "", report: str = "", task_detail: str = "",
) -> Response:
    user = await get_current_user(request, db_session)
    if page < 1 or per_page < 1 or per_page > 500:
        return Response(content=json.dumps({"error": "page должен быть >= 1, per_page — от 1 до 500"}, ensure_ascii=False), media_type="application/json", status_code=400)
    clauses = ["1=1"]
    params: dict = {}

    # B1: зона видимости. story.db не видит таблицу users, поэтому список
    # исполнителей локали для оператора/работника тянем из основной БД заранее.
    if user.effective_role in ("оператор", "работник"):
        executors = [r[0] for r in (await db_session.execute(
            text("SELECT executor_name FROM users WHERE locale = :locale AND executor_name IS NOT NULL"),
            {"locale": user.locale})).fetchall()]
        if not executors:
            return Response(content=json.dumps({"rows": [], "total": 0, "page": page, "per_page": per_page, "filter_counts": {}}, ensure_ascii=False, default=str), media_type="application/json")
        names, bind_params = build_in_clause("ex", executors)
        clauses.append(f"executor IN ({names})")
        params.update(bind_params)
    elif user.effective_role == "менеджер":
        clauses.append("executor_organization = :dept")
        params["dept"] = user.dept

    if search:
        clauses.append("(task_number LIKE :s OR personal_account LIKE :s OR address LIKE :s)")
        params["s"] = f"%{search}%"
    if period_month and period_year:
        clauses.append("done_day LIKE :period")
        params["period"] = f"{period_year}-{period_month.zfill(2)}%"

    for field in ["customer", "task_report", "task_type", "task_source", "grid", "house_type",
                   "municipal_district", "meter_installation_place",
                   "executor_organization", "executor", "report", "task_detail"]:
        val = locals().get(field, "")
        if val:
            clauses.append(f"{field} = :{field}")
            params[field] = val

    where_sql = " AND ".join(clauses)
    columns_sql = ", ".join(STORY_DISPLAY_COLUMNS)

    async with story_session_factory() as story_session:
        count_result = await story_session.execute(
            text(f"SELECT COUNT(*) FROM story_afl WHERE {where_sql}"), params)
        total = count_result.scalar()

        params["limit"] = per_page
        params["offset"] = (page - 1) * per_page
        result = await story_session.execute(
            text(f"SELECT {columns_sql} FROM story_afl WHERE {where_sql} LIMIT :limit OFFSET :offset"), params)
        rows = [dict(row._mapping) for row in result]

        filter_counts: dict = {}
        base_params = {k: v for k, v in params.items() if k not in ("limit", "offset")}
        filter_fields = ["customer", "task_report", "task_type", "task_source", "grid", "house_type",
                         "municipal_district", "meter_installation_place",
                         "executor_organization", "executor", "report", "task_detail"]
        base_where = " AND ".join(clauses)
        for field in filter_fields:
            count_result = await story_session.execute(
                text(f"SELECT {field}, COUNT(*) as cnt FROM story_afl WHERE {base_where} GROUP BY {field} ORDER BY {field}"), base_params)
            filter_counts[field] = [{"value": row[0] or "(пусто)", "count": row[1]} for row in count_result]

    return Response(content=json.dumps({
        "rows": rows, "total": total, "page": page, "per_page": per_page,
        "filter_counts": filter_counts
    }, ensure_ascii=False, default=str), media_type="application/json")


@post("/story-afl/reject", guards=[require_auth])
async def api_reject_story(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    user = await get_current_user(request, db_session)
    if user.effective_role not in ('администратор', 'специалист'):
        return Response(content=json.dumps({"success": False, "error": "Нет прав"}, ensure_ascii=False), media_type="application/json", status_code=403)
    task_numbers = data.get("task_numbers", [])
    if not task_numbers:
        return Response(content=json.dumps({"success": False, "error": "Не выбраны строки"}, ensure_ascii=False), media_type="application/json")
    names, bind_params = build_in_clause("st", task_numbers)
    async with story_session_factory() as story_session:
        result = await story_session.execute(
            text(f"UPDATE story_afl SET task_report = 'Отклонён', task_detail = 'Разногласия' WHERE task_number IN ({names})"), bind_params)
        await story_session.commit()
    return Response(content=json.dumps({"success": True, "updated": result.rowcount}, ensure_ascii=False), media_type="application/json")


story_router = Router("/api", route_handlers=[api_story_afl, api_reject_story])
