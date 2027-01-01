import json
from datetime import date
from urllib.parse import quote

from litestar import Router
from litestar.connection import Request
from litestar.enums import RequestEncodingType
from litestar.handlers import get, post
from litestar.params import Body
from litestar.response import Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from deps import get_current_user, require_auth, role_scope_clauses
from sql import build_in_clause
from services.reestr import (
    DEPT_PREFIXES,
    LOCALE_SUFFIXES,
    generate_reestr_xlsx_bytes,
    max_reestr_seq,
    reestr_sort_key,
)
from services.report_check import is_stop_blocked


_IN_CHUNK = 32500


@post("/reestr", guards=[require_auth])
async def api_reestr(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    task_numbers = data.get("task_numbers", [])
    if not task_numbers:
        return Response(content=json.dumps({"success": False, "error": "Не выбраны строки"}, ensure_ascii=False), media_type="application/json")

    user = await get_current_user(request, db_session)
    scope_clauses, scope_params = role_scope_clauses(user)
    scope_where = (" AND " + " AND ".join(scope_clauses)) if scope_clauses else ""

    all_rows = []
    for i in range(0, len(task_numbers), _IN_CHUNK):
        chunk = task_numbers[i:i + _IN_CHUNK]
        names, bind_params = build_in_clause("tn", chunk)
        result = await db_session.execute(
            text(f"SELECT task_number, task_report, executor_organization, customer, grid, reestr_number, errors, region, municipal_district, duplicate_of, "
                 f"(SELECT locale FROM users WHERE users.executor_name = main_afl.executor LIMIT 1) as locale "
                 f"FROM main_afl WHERE task_number IN ({names}){scope_where}"),
            {**bind_params, **scope_params})
        all_rows.extend([dict(row._mapping) for row in result])

    blocked_set = {
        r["task_number"] for r in all_rows
        if is_stop_blocked(r) or (r.get("duplicate_of") or "").strip()
    }
    rows = [r for r in all_rows if r["task_number"] not in blocked_set]
    blocked = sorted(blocked_set)

    groups: dict = {}
    existing_map: dict = {}
    for r in rows:
        key = (r["executor_organization"], r["customer"], r["grid"], r["task_report"], r["locale"])
        if key not in groups:
            groups[key] = {"task_numbers": [], "dept": r["executor_organization"],
                           "customer": r["customer"], "grid": r["grid"],
                           "task_report": r["task_report"], "locale": r["locale"]}
        groups[key]["task_numbers"].append(r["task_number"])
        existing_map[r["task_number"]] = r["reestr_number"]

    today = date.today()
    reestr_date = today.isoformat()
    invalid_reports = {"Дубли"}
    reestrs = []

    for (dept, customer, grid_val, task_report, locale_val), group in groups.items():
        new_tasks = [tn for tn in group["task_numbers"] if existing_map.get(tn) is None]
        already = [tn for tn in group["task_numbers"] if existing_map.get(tn) is not None]
        display_name = f"{customer} / {grid_val} / {task_report}" if task_report else f"{customer} / {grid_val} / Без категории"

        if task_report is None or task_report == "" or task_report in invalid_reports:
            for i in range(0, len(new_tasks), _IN_CHUNK):
                chunk = new_tasks[i:i + _IN_CHUNK]
                tn_names, tn_params = build_in_clause("rj", chunk)
                await db_session.execute(
                    text(f"UPDATE main_afl SET reestr_number = 'Отклонён' WHERE task_number IN ({tn_names})"), tn_params)
            reestrs.append({"task_report": display_name, "reestr_number": "Отклонён",
                           "count": 0, "skipped": len(already), "rejected": len(new_tasks)})
            continue

        if not new_tasks:
            if already:
                reestrs.append({"task_report": display_name, "reestr_number": existing_map[already[0]],
                               "count": 0, "skipped": len(already), "rejected": 0})
            continue

        prefix = DEPT_PREFIXES.get(dept, "XX")
        suffix = LOCALE_SUFFIXES.get(locale_val, "")
        pattern = f"%-{prefix}{suffix}%" if suffix else f"%-{prefix}%"

        count_result = await db_session.execute(
            text("SELECT reestr_number FROM main_afl WHERE reestr_number LIKE :pattern AND reestr_number != 'Отклонён'"),
            {"pattern": pattern})
        existing_numbers = [row[0] for row in count_result]
        code = f"{prefix}{suffix}"
        count = max_reestr_seq(existing_numbers, code) + 1
        reestr_number = f"А{count}-{code}"

        for i in range(0, len(new_tasks), _IN_CHUNK):
            chunk = new_tasks[i:i + _IN_CHUNK]
            tn_names, tn_params = build_in_clause("rn", chunk)
            await db_session.execute(
                text(f"UPDATE main_afl SET reestr_number = :rn, reestr_date = :rd WHERE task_number IN ({tn_names})"),
                {"rn": reestr_number, "rd": reestr_date, **tn_params})
        reestrs.append({"task_report": display_name, "reestr_number": reestr_number,
                       "count": len(new_tasks), "skipped": len(already), "rejected": 0})

    await db_session.commit()
    return Response(content=json.dumps({"success": True, "reestrs": reestrs, "reestr_date": reestr_date, "blocked": blocked}, ensure_ascii=False), media_type="application/json")


@get("/download-reestr/{reestr_number:str}", guards=[require_auth])
async def api_download_reestr(request: Request, db_session: AsyncSession, reestr_number: str) -> Response:
    user = await get_current_user(request, db_session)
    scope_clauses, scope_params = role_scope_clauses(user)
    scope_where = (" AND " + " AND ".join(scope_clauses)) if scope_clauses else ""
    result = await db_session.execute(
        text(f"SELECT task_report, executor_organization, reestr_date, customer, grid FROM main_afl WHERE reestr_number = :rn{scope_where} LIMIT 1"),
        {"rn": reestr_number, **scope_params})
    row = result.fetchone()
    if not row:
        return Response(content="Реестр не найден", status_code=404)
    task_report, dept, reestr_date, customer, grid = row[0], row[1], row[2], row[3], row[4]
    tasks_result = await db_session.execute(
        text("SELECT task_number FROM main_afl WHERE reestr_number = :rn ORDER BY task_number"), {"rn": reestr_number})
    task_numbers = [r[0] for r in tasks_result]
    output = await generate_reestr_xlsx_bytes(db_session, task_numbers, reestr_number, customer, grid, reestr_date, task_report, dept, user)
    filename = f"Реестр_{reestr_number}.xlsx"
    return Response(content=output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


@post("/reestr/reset", guards=[require_auth])
async def api_reset_reestr(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    task_numbers = data.get("task_numbers", [])
    if not task_numbers:
        return Response(content=json.dumps({"success": False, "error": "Не выбраны строки"}, ensure_ascii=False), media_type="application/json")
    user = await get_current_user(request, db_session)
    scope_clauses, scope_params = role_scope_clauses(user)
    scope_where = (" AND " + " AND ".join(scope_clauses)) if scope_clauses else ""
    names, bind_params = build_in_clause("rs", task_numbers)
    result = await db_session.execute(
        text(f"UPDATE main_afl SET reestr_number = NULL, reestr_date = NULL WHERE task_number IN ({names}){scope_where}"),
        {**bind_params, **scope_params})
    await db_session.commit()
    return Response(content=json.dumps({"success": True, "cleared": result.rowcount}, ensure_ascii=False), media_type="application/json")


@get("/reestr-list", guards=[require_auth])
async def api_reestr_list(request: Request, db_session: AsyncSession) -> Response:
    user = await get_current_user(request, db_session)
    query = "SELECT DISTINCT reestr_number FROM main_afl WHERE reestr_number IS NOT NULL AND reestr_number != 'Отклонён'"
    params = {}
    scope_clauses, scope_params = role_scope_clauses(user)
    if scope_clauses:
        query += " AND " + " AND ".join(scope_clauses)
        params.update(scope_params)
    query += " ORDER BY CAST(substr(reestr_number, 1, instr(reestr_number, '-') - 1) AS INTEGER)"
    result = await db_session.execute(text(query), params)
    reestrs_raw = await db_session.execute(
        text("SELECT DISTINCT reestr_number, task_report, customer FROM main_afl WHERE reestr_number IS NOT NULL AND reestr_number != 'Отклонён'"),
        params)
    reestr_meta = {}
    for row in reestrs_raw:
        if row[0] not in reestr_meta:
            reestr_meta[row[0]] = {"task_report": row[1], "customer": row[2]}
    reestrs = sorted([row[0] for row in result], key=reestr_sort_key)
    return Response(content=json.dumps({"reestrs": reestrs, "meta": reestr_meta}, ensure_ascii=False), media_type="application/json")


@get("/reestr/find", guards=[require_auth])
async def api_reestr_find(request: Request, db_session: AsyncSession, q: str = "") -> Response:
    """Поиск реестра по № задания или лицевому счёту (точное совпадение)."""
    q = q.strip()
    if not q:
        return Response(content=json.dumps({"found": False}, ensure_ascii=False), media_type="application/json")

    user = await get_current_user(request, db_session)
    query = (
        "SELECT reestr_number FROM main_afl "
        "WHERE (task_number = :q COLLATE NOCASE OR personal_account = :q) "
        "AND reestr_number IS NOT NULL AND reestr_number != 'Отклонён'"
    )
    params = {"q": q}
    scope_clauses, scope_params = role_scope_clauses(user)
    if scope_clauses:
        query += " AND " + " AND ".join(scope_clauses)
        params.update(scope_params)
    query += " ORDER BY reestr_number LIMIT 1"

    result = await db_session.execute(text(query), params)
    row = result.fetchone()
    if not row:
        return Response(content=json.dumps({"found": False}, ensure_ascii=False), media_type="application/json")
    return Response(content=json.dumps({"found": True, "reestr_number": row[0]}, ensure_ascii=False), media_type="application/json")


reestr_router = Router("/api", route_handlers=[
    api_reestr, api_download_reestr, api_reset_reestr, api_reestr_list, api_reestr_find,
])

