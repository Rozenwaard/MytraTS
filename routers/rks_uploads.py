"""РКС: новая загрузка заявок ФЛ/ЮЛ, история загрузок и выгрузка выполненных."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

from litestar import Router
from litestar.connection import Request
from litestar.exceptions import NotAuthorizedException
from litestar.handlers import get, post
from litestar.response import Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from data.config import sand_session_factory
from deps import get_current_user, require_auth
from services.rks import PHOTOS_DIR, STATUS_DONE, STATUS_SENT
from services.rks_uploads import (
    FL_FORMAT,
    RKS_OBJECT_TYPE,
    UL_FORMAT,
    WORK_TYPES,
    cancel_rks_upload,
    ensure_rks_upload_schema,
    import_rks_upload,
    parse_rks_upload,
)
from services.rks_readings_export import build_rks_readings_xlsx
from services.rks_readings_ul_export import build_rks_ul_readings_xlsx, fetch_rks_ul_readings
from services.rks_works_export import build_rks_works_xlsx

ADMIN_ROLES = ("администратор", "специалист")
RKS_WORKER_DEPTS = ("Всеволожское отделение", "Сертоловское отделение")
RKS_EXTERNAL_ROLE = "заказчик"


async def _require_uploader(request: Request, db_session: AsyncSession):
    user = await get_current_user(request, db_session)
    if not user:
        raise NotAuthorizedException()
    if user.effective_role in ADMIN_ROLES or user.effective_role == RKS_EXTERNAL_ROLE:
        return user
    if user.effective_role in ("оператор", "работник", "менеджер") and user.dept in RKS_WORKER_DEPTS:
        return user
    raise NotAuthorizedException()


def _json(data: dict, status_code: int = 200) -> Response:
    return Response(content=json.dumps(data, ensure_ascii=False),
                    media_type="application/json", status_code=status_code)


@post("/rks/uploads", guards=[require_auth])
async def api_rks_upload_new(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_uploader(request, db_session)
    form = await request.form()
    file = form.get("file")
    filename = getattr(file, "filename", "") or ""
    if not filename.lower().endswith((".xlsx", ".xls")):
        return _json({"error": "Нужен файл заявок РКС (.xlsx или .xls)"}, 400)

    fl_yul = str(form.get("fl_yul") or "").strip()
    request_number = str(form.get("request_number") or "").strip() or None
    letter_number = str(form.get("letter_number") or "").strip()
    work_type = str(form.get("work_type") or "").strip() or None

    if fl_yul not in (FL_FORMAT, UL_FORMAT):
        return _json({"error": "Укажите формат: ФЛ или ЮЛ"}, 400)
    if not letter_number:
        return _json({"error": "Укажите исходящий номер письма"}, 400)
    if work_type not in WORK_TYPES:
        return _json({"error": "Выберите вид работ: Проверка или Инструментальная проверка"}, 400)

    content = await file.read()
    try:
        parsed = parse_rks_upload(content, fl_yul, work_type)
    except ValueError as exc:
        return _json({"error": str(exc)}, 400)
    if not parsed.get("rows"):
        return _json({
            "error": "В файле не найдено корректных строк",
            "errors": parsed.get("errors", []),
            "total": parsed.get("total", 0),
        }, 400)

    now = datetime.now()
    async with sand_session_factory() as sand_session:
        result = await import_rks_upload(
            sand_session,
            user_id=user.id,
            fl_yul=fl_yul,
            filename=filename,
            content=content,
            request_number=request_number,
            letter_number=letter_number,
            work_type=work_type,
            parsed=parsed,
            now=now,
        )
        await sand_session.commit()

    return _json({
        "success": True,
        "upload_id": result["upload_id"],
        "rows_imported": result["rows_imported"],
        "rows_skipped": result["rows_skipped"],
        "errors": result["errors"],
    })


@get("/rks/uploads", guards=[require_auth])
async def api_rks_uploads(request: Request, db_session: AsyncSession,
                          limit: int = 50, offset: int = 0) -> Response:
    user = await _require_uploader(request, db_session)
    where = ""
    params: dict = {
        "limit": max(1, min(limit, 200)),
        "offset": max(0, offset),
        "done": STATUS_DONE,
        "sent": STATUS_SENT,
    }
    if user.effective_role == RKS_EXTERNAL_ROLE:
        where = " WHERE (customer = 'РКС' OR created_by = :uid)"
        params["uid"] = user.id
    async with sand_session_factory() as sand_session:
        await ensure_rks_upload_schema(sand_session)
        rows = (await sand_session.execute(text(
            "SELECT id, created_at, created_by, source_format, source_filename, "
            "request_number, letter_number, work_type, customer, grid, rows_total, rows_imported, "
            "rows_skipped, errors_json, "
            "(SELECT COUNT(*) FROM rks_task t WHERE t.upload_id = rks_upload.id) AS tasks_total, "
            "(SELECT COUNT(*) FROM rks_task t WHERE t.upload_id = rks_upload.id "
            " AND t.status IN (:done, :sent)) AS tasks_kept, "
            "(SELECT COUNT(*) FROM rks_task t WHERE t.upload_id = rks_upload.id "
            " AND (t.status IS NULL OR t.status NOT IN (:done, :sent))) AS tasks_deletable "
            "FROM rks_upload" + where +
            " ORDER BY id DESC LIMIT :limit OFFSET :offset"), params)).mappings().all()
    items = []
    for r in rows:
        item = dict(r)
        try:
            item["errors"] = json.loads(item.pop("errors_json") or "[]")
        except Exception:
            item["errors"] = []
        items.append(item)
    return _json({"items": items})


@post("/rks/uploads/{upload_id:int}/cancel", guards=[require_auth])
async def api_rks_upload_cancel(request: Request, db_session: AsyncSession,
                                upload_id: int) -> Response:
    user = await _require_uploader(request, db_session)
    async with sand_session_factory() as sand_session:
        await ensure_rks_upload_schema(sand_session)
        if user.effective_role == RKS_EXTERNAL_ROLE:
            upload = (await sand_session.execute(text(
                "SELECT customer, created_by FROM rks_upload WHERE id = :id"),
                {"id": upload_id})).mappings().first()
            if upload is None or not (
                upload["customer"] == "РКС" or upload["created_by"] == user.id
            ):
                return _json({"error": "Загрузка не найдена"}, 404)
        try:
            result = await cancel_rks_upload(sand_session, upload_id)
        except LookupError as exc:
            return _json({"error": str(exc)}, 404)
        except ValueError as exc:
            return _json({"error": str(exc)}, 409)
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

    return _json(result)


@get("/rks/uploads/export", guards=[require_auth])
async def api_rks_uploads_export(request: Request, db_session: AsyncSession,
                                 upload_id: int | None = None) -> Response:
    user = await _require_uploader(request, db_session)
    async with sand_session_factory() as sand_session:
        await ensure_rks_upload_schema(sand_session)
        where = "t.status IN (:done, :sent) AND u.created_by IS NOT NULL"
        params: dict = {"done": STATUS_DONE, "sent": STATUS_SENT}
        if user.effective_role == RKS_EXTERNAL_ROLE:
            where += " AND (t.customer = 'РКС' OR u.customer = 'РКС' OR u.created_by = :uid)"
            params["uid"] = user.id
        if upload_id is not None:
            where += " AND t.upload_id = :upload_id"
            params["upload_id"] = upload_id

        rows = (await sand_session.execute(text(
            "SELECT t.task_number, t.task_text, t.work_type, t.work_type_raw, t.status, "
            "t.assignee, t.source_file, t.source_row, t.upload_id, "
            "p.address, p.meter_model, p.phase, p.meter_serial, c.contract_number, c.energy_object_code, "
            "c.consumer_name, c.phone, c.fl_yul, "
            "u.request_number, u.letter_number, u.created_at AS uploaded_at, "
            "u.source_format, u.source_filename, "
            "r.done_day, r.result, r.violations, r.t1, r.t2, r.t3, r.tariff_count, r.norm, "
            "r.acts, r.instrumental_conclusion, r.meter_admission_result, "
            "r.meter_rejection_reason, r.meter_serial_number "
            "FROM rks_task t "
            "JOIN rks_consumer_point p ON p.id = t.point_id "
            "JOIN rks_consumer c ON c.id = p.consumer_id "
            "JOIN rks_upload u ON u.id = t.upload_id "
            "LEFT JOIN rks_mobile_reports r ON r.rowid = ("
            "SELECT r2.rowid FROM rks_mobile_reports r2 WHERE r2.task_number = t.task_number "
            "ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1) "
            "WHERE " + where + " ORDER BY t.id"), params)).mappings().all()
        task_numbers = [r["task_number"] for r in rows if r["task_number"]]
        photos_by_task: dict[str, list[dict]] = {}
        if task_numbers:
            names = ", ".join(f":p{i}" for i in range(len(task_numbers)))
            photo_params = {f"p{i}": tn for i, tn in enumerate(task_numbers)}
            photos = (await sand_session.execute(text(
                "SELECT id, task_number, photo_type, caption FROM rks_mobile_photos "
                "WHERE task_number IN (" + names + ") ORDER BY task_number, id"), photo_params)).mappings().all()
            for p in photos:
                photos_by_task.setdefault(p["task_number"], []).append(dict(p))

    if not rows:
        return _json({"error": "Нет выполненных работ для выгрузки"}, 404)
    export_rows = [dict(r) for r in rows]
    if user.effective_role == RKS_EXTERNAL_ROLE:
        for row in export_rows:
            row["norm"] = None
    output = build_rks_works_xlsx(export_rows, photos_by_task, str(request.base_url))
    filename = "РКС_выполненные.xlsx"
    return Response(
        content=output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@get("/rks/uploads/readings", guards=[require_auth])
async def api_rks_readings(request: Request, db_session: AsyncSession) -> Response:
    user = await _require_uploader(request, db_session)
    today = date.today()
    date_from = today.replace(day=1)
    async with sand_session_factory() as sand_session:
        await ensure_rks_upload_schema(sand_session)
        where = (
            "t.status IN (:done, :sent) AND u.created_by IS NOT NULL "
            "AND c.fl_yul = 'ФЛ' "
            "AND COALESCE(r.done_day, t.work_date) BETWEEN :date_from AND :date_to"
        )
        params: dict = {
            "done": STATUS_DONE, "sent": STATUS_SENT,
            "date_from": date_from.isoformat(), "date_to": today.isoformat(),
        }
        if user.effective_role == RKS_EXTERNAL_ROLE:
            where += " AND (t.customer = 'РКС' OR u.customer = 'РКС' OR u.created_by = :uid)"
            params["uid"] = user.id
        rows = (await sand_session.execute(text(
            "SELECT p.address, p.apartment, p.object_type, c.energy_object_code, c.contract_number, "
            "COALESCE(r.done_day, t.work_date) AS done_day, r.t1, r.t2 "
            "FROM rks_task t "
            "JOIN rks_consumer_point p ON p.id = t.point_id "
            "JOIN rks_consumer c ON c.id = p.consumer_id "
            "JOIN rks_upload u ON u.id = t.upload_id "
            "LEFT JOIN rks_mobile_reports r ON r.rowid = ("
            "SELECT r2.rowid FROM rks_mobile_reports r2 WHERE r2.task_number = t.task_number "
            "ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1) "
            "WHERE " + where + " ORDER BY t.id"), params)).mappings().all()
    if not rows:
        return _json({"error": "Нет выполненных работ для реестра показаний"}, 404)
    readings = []
    for row in rows:
        item = dict(row)
        item["object_type"] = RKS_OBJECT_TYPE
        item["apartment"] = None
        readings.append(item)
    output = build_rks_readings_xlsx(readings)
    filename = "Показания ФЛ.xlsx"
    return Response(
        content=output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@get("/rks/uploads/readings-ul", guards=[require_auth])
async def api_rks_readings_ul(request: Request, db_session: AsyncSession) -> Response:
    await _require_uploader(request, db_session)
    today = date.today()
    date_from = today.replace(day=1)
    async with sand_session_factory() as sand_session:
        await ensure_rks_upload_schema(sand_session)
        rows = await fetch_rks_ul_readings(sand_session, date_from, today)
    if not rows:
        return _json({"error": "Нет выполненных работ РКС по ЮЛ с показаниями за текущий период"}, 404)
    output = build_rks_ul_readings_xlsx(rows, date_from, today)
    filename = f"Показания ЮЛ {date_from:%d.%m.%Y}-{today:%d.%m.%Y}.xlsx"
    return Response(
        content=output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


rks_uploads_router = Router("/api", route_handlers=[
    api_rks_upload_new, api_rks_uploads, api_rks_upload_cancel,
    api_rks_uploads_export, api_rks_readings, api_rks_readings_ul,
])
