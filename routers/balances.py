"""Балансы: загрузка выгрузки и реестры в mytra.db."""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from urllib.parse import quote

from litestar import Router
from litestar.connection import Request
from litestar.enums import RequestEncodingType
from litestar.exceptions import NotAuthorizedException
from litestar.handlers import get, post
from litestar.params import Body
from litestar.response import Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from data.config import async_session_factory
from deps import get_current_user, require_auth
from services.balances import (
    COEXECUTOR_REQUIRED_WORKS,
    ensure_balances_schema,
    parse_balances_workbook,
    read_users,
    read_work_norms,
    read_workers,
    merge_balances,
)
from services.reestr import _build_reestr_xlsx, max_reestr_seq, reestr_code, reestr_sort_key


async def _require_balances_user(request: Request, db_session: AsyncSession):
    user = await get_current_user(request, db_session)
    if not user or user.effective_role == "заказчик":
        raise NotAuthorizedException()
    return user


def _json(data: dict, status_code: int = 200) -> Response:
    return Response(content=json.dumps(data, ensure_ascii=False),
                    media_type="application/json", status_code=status_code)


def _date_ru(value: str | None) -> str:
    if not value:
        return ""
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d.%m.%Y")
    except ValueError:
        return value


@post("/balances/upload", guards=[require_auth])
async def api_balances_upload(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_balances_user(request, db_session)
    if user.effective_role != "администратор":
        return _json({"error": "Загружать Балансы может только администратор"}, 403)

    form = await request.form()
    file = form.get("file")
    filename = getattr(file, "filename", "") or ""
    if not filename.lower().endswith(".xlsx"):
        return _json({"error": "Нужен файл Балансов .xlsx"}, 400)
    content = await file.read()
    now = datetime.now()
    async with async_session_factory() as session:
        users = await read_users(session)
        work_norms = await read_work_norms(session)
        try:
            parsed = parse_balances_workbook(content, users, work_norms)
        except ValueError as exc:
            return _json({"error": str(exc)}, 400)
        if not parsed["rows"]:
            return _json({
                "error": "В файле не осталось строк для загрузки",
                "rows_total": parsed["rows_total"],
                "rows_with_act": parsed["rows_with_act"],
                "skipped_unmatched_executor": parsed["skipped_unmatched_executor"],
                "unmatched_executors": parsed["unmatched_executors"],
            }, 400)
        merge_stats = await merge_balances(session, parsed["rows"], now)

    result = {key: value for key, value in parsed.items() if key not in ("rows", "unmatched_by_name")}
    return _json({
        "success": True,
        **result,
        **merge_stats,
        "loaded_at": now.strftime("%Y-%m-%d %H:%M:%S"),
    })


@get("/balances", guards=[require_auth])
async def api_balances_list(
    request: Request, db_session: AsyncSession,
    page: int = 1, page_size: int = 2000,
    search: str = "", reestr: str = "", only_without_reestr: bool = False,
    branch: str = "", executor: str = "", work: str = "", report: str = "",
    department: str = "",
) -> Response:
    await _require_balances_user(request, db_session)
    page = max(1, page)
    page_size = max(1, min(page_size, 2000))
    where: list[str] = []
    params: dict = {}
    q = search.strip()
    if q:
        where.append(
            "(eo_number LIKE :q OR executor LIKE :q OR address LIKE :q "
            "OR route_number LIKE :q OR district LIKE :q OR task_report LIKE :q)"
        )
        params["q"] = f"%{q}%"
    if reestr:
        where.append("reestr_number = :reestr")
        params["reestr"] = reestr
    if branch:
        where.append("grid = :branch")
        params["branch"] = branch
    if executor:
        where.append("executor = :executor")
        params["executor"] = executor
    if work:
        where.append("task_report = :work")
        params["work"] = work
    if department:
        where.append("department = :department")
        params["department"] = department
    if report:
        if report == "__none__":
            where.append("(report IS NULL OR TRIM(report) = '')")
        else:
            where.append("report = :report")
            params["report"] = report
    if only_without_reestr:
        where.append("(reestr_number IS NULL OR TRIM(reestr_number) = '')")
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""

    async with async_session_factory() as session:
        await ensure_balances_schema(session)
        total = (await session.execute(text(
            "SELECT COUNT(*) FROM mobnuis" + where_sql), params)).scalar() or 0
        rows = (await session.execute(text(
            "SELECT * FROM mobnuis" + where_sql +
            " ORDER BY source_row, id LIMIT :limit OFFSET :offset"),
            {**params, "limit": page_size, "offset": (page - 1) * page_size})).mappings().all()
        filter_rows = (await session.execute(text(
            "SELECT "
            "GROUP_CONCAT(DISTINCT grid) AS grids, "
            "GROUP_CONCAT(DISTINCT executor) AS executors, "
            "GROUP_CONCAT(DISTINCT task_report) AS works, "
            "GROUP_CONCAT(DISTINCT report) AS reports, "
            "GROUP_CONCAT(DISTINCT department) AS departments "
            "FROM mobnuis"))).mappings().first()
        def split_values(value: str | None) -> list[str]:
            return sorted({v for v in (value or "").split(",") if v})
        workers = await read_workers(session)
        filters = {
            "branches": split_values(filter_rows["grids"]),
            "executors": sorted(
                set(split_values(filter_rows["executors"]))
                | {w["full_name"] for w in workers if w.get("full_name")}
            ),
            "works": split_values(filter_rows["works"]),
            "reports": split_values(filter_rows["reports"]),
            "departments": sorted(
                set(split_values(filter_rows["departments"]))
                | {w["dept"] for w in workers if w.get("dept")}
            ),
        }

    return _json({
        "rows": [dict(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "filters": filters,
        "workers": workers,
    })


@get("/balances/reestr-list", guards=[require_auth])
async def api_balances_reestr_list(request: Request, db_session: AsyncSession) -> Response:
    await _require_balances_user(request, db_session)
    async with async_session_factory() as session:
        await ensure_balances_schema(session)
        rows = (await session.execute(text(
            "SELECT reestr_number, MIN(reestr_date) AS reestr_date, MIN(report) AS report, "
            "MIN(department) AS department, MIN(locale) AS locale, MIN(grid) AS grid, "
            "MIN(task_report) AS task_report, COUNT(*) AS count "
            "FROM mobnuis WHERE reestr_number IS NOT NULL AND TRIM(reestr_number) <> '' "
            "GROUP BY reestr_number"))).mappings().all()
    reestrs = sorted([r["reestr_number"] for r in rows], key=reestr_sort_key)
    meta = {
        r["reestr_number"]: {
            "reestr_date": r["reestr_date"],
            "report": r["report"],
            "department": r["department"],
            "locale": r["locale"],
            "grid": r["grid"],
            "task_report": r["task_report"],
            "count": r["count"],
        }
        for r in rows
    }
    return _json({"reestrs": reestrs, "meta": meta})


@post("/balances/reestr", guards=[require_auth])
async def api_balances_create_reestr(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_balances_user(request, db_session)
    raw_ids = data.get("ids") or []
    try:
        ids = [int(x) for x in raw_ids]
    except (TypeError, ValueError):
        return _json({"error": "Некорректные идентификаторы строк"}, 400)
    if not ids:
        return _json({"error": "Не выбраны строки"}, 400)

    reestr_date = date.today().isoformat()
    async with async_session_factory() as session:
        await ensure_balances_schema(session)
        names = ", ".join(f":id{i}" for i in range(len(ids)))
        params = {f"id{i}": value for i, value in enumerate(ids)}
        rows = (await session.execute(text(
            f"SELECT id, department, locale, grid, task_report, reestr_number, co_executors, duplicate_of "
            f"FROM mobnuis WHERE id IN ({names})"), params)).mappings().all()
        eligible = [
            r for r in rows
            if not (r["duplicate_of"] or "").strip()
            and not r["reestr_number"]
            and not (
                r["task_report"] in COEXECUTOR_REQUIRED_WORKS
                and not (r["co_executors"] or "").strip()
            )
        ]
        skipped = len(rows) - len(eligible)
        groups: dict[tuple, list[int]] = {}
        for r in eligible:
            key = (r["department"], r["locale"], r["grid"], r["task_report"])
            groups.setdefault(key, []).append(r["id"])

        existing_numbers = (await session.execute(text(
            "SELECT reestr_number FROM mobnuis WHERE reestr_number IS NOT NULL "
            "AND TRIM(reestr_number) <> ''"))).scalars().all()
        seq_by_code: dict[str, int] = {}
        reestrs = []
        for (dept, locale, grid, task_report), group_ids in groups.items():
            code = reestr_code(dept, locale)
            if code not in seq_by_code:
                seq_by_code[code] = max_reestr_seq(existing_numbers, code)
            seq_by_code[code] += 1
            rn = f"Б{seq_by_code[code]}-{code}"
            id_names = ", ".join(f":rid{i}" for i in range(len(group_ids)))
            id_params = {f"rid{i}": value for i, value in enumerate(group_ids)}
            await session.execute(text(
                f"UPDATE mobnuis SET reestr_number = :rn, reestr_date = :rd, status = 'Отправлено' "
                f"WHERE id IN ({id_names})"), {"rn": rn, "rd": reestr_date, **id_params})
            reestrs.append({
                "name": f"{dept or '-'} / {locale or '-'} / {grid or '-'} / {task_report or '-'}",
                "reestr_number": rn,
                "count": len(group_ids),
            })
        await session.commit()

    return _json({"success": True, "reestrs": reestrs, "skipped": skipped, "reestr_date": reestr_date})


@post("/balances/report", guards=[require_auth])
async def api_balances_to_report(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    user = await _require_balances_user(request, db_session)
    if user.effective_role != "администратор":
        return _json({"error": "Отправлять Балансы в отчёт может только администратор"}, 403)
    raw_ids = data.get("ids") or []
    try:
        ids = [int(x) for x in raw_ids]
    except (TypeError, ValueError):
        return _json({"error": "Некорректные идентификаторы строк"}, 400)
    if not ids:
        return _json({"error": "Не выбраны строки"}, 400)
    period = str(data.get("period") or "").strip().replace("-", " ")
    if not re.fullmatch(r"\d{4} (0[1-9]|1[0-2])", period):
        return _json({"error": "Выберите отчётный период (ГГГГ-ММ)"}, 400)

    async with async_session_factory() as session:
        await ensure_balances_schema(session)
        names = ", ".join(f":id{i}" for i in range(len(ids)))
        params = {f"id{i}": value for i, value in enumerate(ids)}
        rows = (await session.execute(text(
            f"SELECT id, reestr_number, report FROM mobnuis WHERE id IN ({names})"), params)).mappings().all()
        eligible = [
            r for r in rows
            if (r["reestr_number"] or "").strip() and not (r["report"] or "").strip()
        ]
        skipped = len(rows) - len(eligible)
        if not eligible:
            return _json({
                "error": "Нет выбранных строк с реестром и без отчёта",
                "skipped": skipped,
            }, 400)
        eligible_ids = [r["id"] for r in eligible]
        id_names = ", ".join(f":rid{i}" for i in range(len(eligible_ids)))
        id_params = {f"rid{i}": value for i, value in enumerate(eligible_ids)}
        await session.execute(text(
            f"UPDATE mobnuis SET report = :period WHERE id IN ({id_names})"),
            {"period": period, **id_params})
        await session.commit()

    return _json({
        "success": True,
        "updated": len(eligible),
        "skipped": skipped,
        "period": period,
    })


@post("/balances/co-executor", guards=[require_auth])
async def api_balances_set_coexecutor(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_balances_user(request, db_session)
    try:
        row_id = int(data.get("id"))
    except (TypeError, ValueError):
        return _json({"error": "Некорректная строка"}, 400)
    co_executor = str(data.get("co_executor") or "").strip()
    if not co_executor:
        return _json({"error": "Выберите соисполнителя"}, 400)

    async with async_session_factory() as session:
        await ensure_balances_schema(session)
        row = (await session.execute(text(
            "SELECT id, task_report, department, executor, reestr_number FROM mobnuis WHERE id = :id"),
            {"id": row_id})).mappings().first()
        if row is None:
            return _json({"error": "Строка не найдена"}, 404)
        if row["task_report"] not in COEXECUTOR_REQUIRED_WORKS:
            return _json({"error": "Соисполнитель не требуется для этого вида работ"}, 400)
        if co_executor == (row["executor"] or "").strip():
            return _json({"error": "Первый исполнитель не может быть соисполнителем"}, 400)
        workers = await read_workers(session)
        if not any(
            w["full_name"] == co_executor and w["dept"] == row["department"]
            for w in workers
        ):
            return _json({"error": "Соисполнитель должен быть из отделения первого исполнителя"}, 400)
        await session.execute(text(
            "UPDATE mobnuis SET co_executors = :co WHERE id = :id"),
            {"co": co_executor, "id": row_id})
        await session.commit()
    return _json({"success": True, "co_executor": co_executor})


@post("/balances/reestr/reset", guards=[require_auth])
async def api_balances_reset_reestr(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    await _require_balances_user(request, db_session)
    raw_ids = data.get("ids") or []
    try:
        ids = [int(x) for x in raw_ids]
    except (TypeError, ValueError):
        return _json({"error": "Некорректные идентификаторы строк"}, 400)
    if not ids:
        return _json({"error": "Не выбраны строки"}, 400)
    names = ", ".join(f":id{i}" for i in range(len(ids)))
    params = {f"id{i}": value for i, value in enumerate(ids)}
    async with async_session_factory() as session:
        await ensure_balances_schema(session)
        result = await session.execute(text(
            f"UPDATE mobnuis SET reestr_number = NULL, reestr_date = NULL, status = 'Выполнено' "
            f"WHERE id IN ({names})"),
            params)
        await session.commit()
    return _json({"success": True, "cleared": result.rowcount or 0})


@get("/balances/download-reestr/{reestr_number:str}", guards=[require_auth])
async def api_balances_download_reestr(
    request: Request, db_session: AsyncSession, reestr_number: str,
) -> Response:
    user = await _require_balances_user(request, db_session)
    async with async_session_factory() as session:
        await ensure_balances_schema(session)
        header = (await session.execute(text(
            "SELECT MIN(reestr_date) AS reestr_date, MIN(task_report) AS task_report, "
            "MIN(grid) AS grid, MIN(department) AS department "
            "FROM mobnuis WHERE reestr_number = :rn"), {"rn": reestr_number})).mappings().first()
        if header is None or header["reestr_date"] is None:
            return _json({"error": "Реестр не найден"}, 404)
        rows = (await session.execute(text(
            "SELECT route_number, eo_number, meter_number, address, act_date "
            "FROM mobnuis WHERE reestr_number = :rn ORDER BY source_row, id"),
            {"rn": reestr_number})).mappings().all()
        dept = header["department"] or ""
        chief = (await session.execute(text(
            "SELECT full_name FROM users WHERE dept = :dept AND position = 'Начальник отделения' LIMIT 1"),
            {"dept": dept})).scalar() or (user.full_name if user else "")
        data_rows = [
            {
                "task_number": r["route_number"] or r["eo_number"] or "",
                "personal_account": r["eo_number"] or "",
                "meter_number": r["meter_number"] or "",
                "address": r["address"] or "",
                "done_day": _date_ru(r["act_date"]),
            }
            for r in rows
        ]

    output = await _to_thread_reestr(
        data_rows, chief, _date_ru(header["reestr_date"]), reestr_number,
        "Балансы", header["grid"] or "", header["task_report"] or "", "balances",
    )
    filename = f"Реестр_{reestr_number}.xlsx"
    return Response(
        content=output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


async def _to_thread_reestr(*args) -> bytes:
    import asyncio
    return await asyncio.to_thread(_build_reestr_xlsx, *args)


balances_router = Router("/api", route_handlers=[
    api_balances_upload, api_balances_list, api_balances_reestr_list,
    api_balances_create_reestr, api_balances_to_report, api_balances_set_coexecutor,
    api_balances_reset_reestr, api_balances_download_reestr,
])
