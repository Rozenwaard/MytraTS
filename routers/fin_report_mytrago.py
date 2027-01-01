"""API вкладки MytraGo → Финотчёт (owntask + последние отчёты)."""
from __future__ import annotations

import json
from urllib.parse import quote

from litestar import Router
from litestar.connection import Request
from litestar.datastructures import UploadFile
from litestar.enums import RequestEncodingType
from litestar.handlers import get, post
from litestar.params import Body
from litestar.response import Response
from sqlalchemy.ext.asyncio import AsyncSession

from data.config import sand_session_factory
from deps import get_current_user, require_auth
from services.fin_report_mytrago import (
    _period_fmt,
    add_tasks_to_period,
    build_mytrago_depts,
    build_mytrago_fin,
    build_mytrago_periods,
    discrepancies_discard,
    discrepancies_rollback,
    discrepancies_update,
    download_period,
    fetch_mytrago_rows,
    rollback_period,
    supplement_candidates,
    supplement_period,
)


async def _require_admin(request: Request, db_session: AsyncSession):
    user = await get_current_user(request, db_session)
    if not user or user.effective_role != "администратор":
        raise PermissionError("Нет прав")
    return user


def _error(message: str, status_code: int = 403) -> Response:
    return Response(content=json.dumps({"error": message}, ensure_ascii=False),
                    media_type="application/json", status_code=status_code)


def _has_report(rows: list[dict], period: str) -> bool:
    if not period:
        return False
    fmt = _period_fmt(period)
    return any(_period_fmt(r.get("report") or "") == fmt for r in rows)


@get("/fin-report/mytrago", guards=[require_auth])
async def api_mytrago_fin_report(request: Request, db_session: AsyncSession,
                                 period: str = "") -> Response:
    try:
        await _require_admin(request, db_session)
    except PermissionError:
        return _error("Нет прав")
    async with sand_session_factory() as sand_session:
        rows = await fetch_mytrago_rows(sand_session, db_session)
    has_report = _has_report(rows, period)
    return Response(content=json.dumps(
        build_mytrago_fin(rows, period, has_report), ensure_ascii=False, default=str),
        media_type="application/json")


@get("/fin-report/mytrago/periods", guards=[require_auth])
async def api_mytrago_fin_periods(request: Request, db_session: AsyncSession) -> Response:
    try:
        await _require_admin(request, db_session)
    except PermissionError:
        return _error("Нет прав")
    async with sand_session_factory() as sand_session:
        rows = await fetch_mytrago_rows(sand_session, db_session)
    return Response(content=json.dumps(
        build_mytrago_periods(rows), ensure_ascii=False, default=str),
        media_type="application/json")


@get("/fin-report/mytrago/depts", guards=[require_auth])
async def api_mytrago_fin_depts(request: Request, db_session: AsyncSession,
                                period: str = "") -> Response:
    try:
        await _require_admin(request, db_session)
    except PermissionError:
        return _error("Нет прав")
    empty = {"org": "", "total": 0, "successful": 0, "unsuccessful": 0,
             "done": 0, "nedopusk": 0, "not_closed": 0, "sum": 0}
    if not period:
        return Response(content=json.dumps({"rows": [], "total": empty}, ensure_ascii=False),
                        media_type="application/json")
    async with sand_session_factory() as sand_session:
        rows = await fetch_mytrago_rows(sand_session, db_session)
    has_report = _has_report(rows, period)
    return Response(content=json.dumps(
        build_mytrago_depts(rows, period, has_report), ensure_ascii=False, default=str),
        media_type="application/json")


@get("/fin-report/mytrago/supplement-sum", guards=[require_auth])
async def api_mytrago_fin_supplement_sum(request: Request, db_session: AsyncSession,
                                         period: str = "") -> Response:
    try:
        await _require_admin(request, db_session)
    except PermissionError:
        return _error("Нет прав")
    if not period:
        return Response(content=json.dumps({"rle": 0, "rks": 0}, ensure_ascii=False),
                        media_type="application/json")
    async with sand_session_factory() as sand_session:
        rows = await fetch_mytrago_rows(sand_session, db_session)
    candidates = supplement_candidates(rows, period)
    result = {"rle": 0.0, "rks": 0.0}
    for row in candidates:
        result[row["customer_key"]] = result.get(row["customer_key"], 0.0) + row["price"]
    return Response(content=json.dumps(
        {key: round(value, 2) for key, value in result.items()}, ensure_ascii=False),
        media_type="application/json")


@post("/fin-report/mytrago/add", guards=[require_auth])
async def api_mytrago_fin_add(request: Request, db_session: AsyncSession,
                              data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    try:
        await _require_admin(request, db_session)
    except PermissionError:
        return _error("Нет прав")
    period = (data.get("period") or "").strip()
    if not period:
        return _error("Не выбран период", 400)
    async with sand_session_factory() as sand_session:
        result = await add_tasks_to_period(sand_session, db_session, period)
    return Response(content=json.dumps(result, ensure_ascii=False),
                    media_type="application/json")


@post("/fin-report/mytrago/download", guards=[require_auth])
async def api_mytrago_fin_download(request: Request, db_session: AsyncSession,
                                   data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    try:
        await _require_admin(request, db_session)
    except PermissionError:
        return _error("Нет прав")
    period = (data.get("period") or "").strip()
    if not period:
        return _error("Не выбран период", 400)
    async with sand_session_factory() as sand_session:
        try:
            result = await download_period(sand_session, db_session, period)
        except ValueError as exc:
            return _error(str(exc), 400)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(result['filename'])}",
        "X-Added": str(result["added"]),
        "X-Rows": str(result["rows"]),
    }
    return Response(
        content=result["data"],
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )


@post("/fin-report/mytrago/supplement", guards=[require_auth])
async def api_mytrago_fin_supplement(request: Request, db_session: AsyncSession,
                                     data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    try:
        await _require_admin(request, db_session)
    except PermissionError:
        return _error("Нет прав")
    period = (data.get("period") or "").strip()
    customer = (data.get("customer") or "").strip()
    if not period:
        return _error("Не выбран период", 400)
    async with sand_session_factory() as sand_session:
        result = await supplement_period(sand_session, db_session, period, customer)
    return Response(content=json.dumps(result, ensure_ascii=False),
                    media_type="application/json")


@post("/fin-report/mytrago/rollback", guards=[require_auth])
async def api_mytrago_fin_rollback(request: Request, db_session: AsyncSession,
                                   data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    try:
        await _require_admin(request, db_session)
    except PermissionError:
        return _error("Нет прав")
    period = (data.get("period") or "").strip()
    if not period:
        return _error("Не выбран период", 400)
    async with sand_session_factory() as sand_session:
        result = await rollback_period(sand_session, db_session, period)
    return Response(content=json.dumps(result, ensure_ascii=False),
                    media_type="application/json")


@post("/fin-report/mytrago/discrepancies", guards=[require_auth])
async def api_mytrago_fin_discrepancies(
    request: Request, db_session: AsyncSession,
    data: UploadFile = Body(media_type=RequestEncodingType.MULTI_PART),
) -> Response:
    try:
        await _require_admin(request, db_session)
    except PermissionError:
        return _error("Нет прав")
    if not data or not data.filename.lower().endswith(".txt"):
        return _error("Нужен файл .txt", 400)
    raw = await data.read()
    text_content = None
    for enc in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            text_content = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text_content is None:
        return _error("Не удалось прочитать txt (кодировка)", 400)
    numbers = [line.strip() for line in text_content.splitlines() if line.strip()]
    if not numbers:
        return _error("Файл пуст", 400)
    async with sand_session_factory() as sand_session:
        result = await discrepancies_update(sand_session, db_session, numbers)
    return Response(content=json.dumps(result, ensure_ascii=False),
                    media_type="application/json")


@post("/fin-report/mytrago/discrepancies/rollback", guards=[require_auth])
async def api_mytrago_fin_discrepancies_rollback(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    try:
        await _require_admin(request, db_session)
    except PermissionError:
        return _error("Нет прав")
    async with sand_session_factory() as sand_session:
        try:
            result = await discrepancies_rollback(sand_session, db_session, (data or {}).get("batch_id"))
        except LookupError:
            return _error("Нет снимка для отката", 404)
    return Response(content=json.dumps(result, ensure_ascii=False),
                    media_type="application/json")


@post("/fin-report/mytrago/discrepancies/discard", guards=[require_auth])
async def api_mytrago_fin_discrepancies_discard(
    request: Request, db_session: AsyncSession,
    data: dict = Body(media_type=RequestEncodingType.JSON),
) -> Response:
    try:
        await _require_admin(request, db_session)
    except PermissionError:
        return _error("Нет прав")
    async with sand_session_factory() as sand_session:
        try:
            await discrepancies_discard(sand_session, (data or {}).get("batch_id"))
        except ValueError as exc:
            return _error(str(exc), 400)
    return Response(content=json.dumps({"success": True}, ensure_ascii=False),
                    media_type="application/json")


fin_report_mytrago_router = Router("/api", route_handlers=[
    api_mytrago_fin_report, api_mytrago_fin_periods, api_mytrago_fin_depts,
    api_mytrago_fin_supplement_sum, api_mytrago_fin_add, api_mytrago_fin_download,
    api_mytrago_fin_supplement,
    api_mytrago_fin_rollback, api_mytrago_fin_discrepancies,
    api_mytrago_fin_discrepancies_rollback, api_mytrago_fin_discrepancies_discard,
])
