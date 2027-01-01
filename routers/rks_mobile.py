"""Мобильный контур РКС: привязка устройств, синк заданий, приём отчётов и фото.

Авторизация мобильных запросов — по токену устройства (Bearer / X-Device-Token),
пароль полевым не выдаём. Админский эндпоинт выдачи кода — под session + ролью.
"""
import asyncio
import hashlib
import json
import os
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from litestar import Router
from litestar.connection import Request
from litestar.enums import RequestEncodingType
from litestar.exceptions import NotAuthorizedException
from litestar.handlers import get, post
from litestar.params import Body
from litestar.response import Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from data.config import sand_session_factory
from deps import get_current_user, require_auth
from services.assignees import collapse_completed_assignees
from services.rks import (ALCOR_TITLE, DICT_KINDS, PHOTOS_DIR, STATUS_ASSIGNED,
                          STATUS_CREATED, STATUS_DONE, STATUS_IN_WORK, STATUS_MP,
                          STATUS_SENT, normalize_report_work_type, resolve_short)
from services.rks_uploads import ensure_rks_upload_schema
from services.rks_slots import planned_end

ADMIN_ROLES = ("администратор", "специалист")
FIELD_WORKER_POSITIONS = ("Инженер 1 категории", "Инженер 2 категории", "Контролёр")

# Колонки отчёта (кроме client_op_id/device_id/task_number/created_at/submitted_at).
REPORT_FIELDS = [
    "status", "object_detected", "object_present", "object_in_operation", "object_purpose",
    "is_connected", "connected_to_mkd", "inspection_admitted", "no_access", "high_pu", "vpu_no_remote",
    "network_object_type", "network_object_name",
    "meter_installation_place", "meter_inspection_results", "t1", "t2", "t3", "final_meter_status",
    "meter_installation_zone", "bypass", "no_damage", "seals_ok", "damage_reasons", "seal_reasons",
    "mpi_expired", "restore_account", "binding_incorrect", "meter_absent", "scenario_fail_reason",
    "readings_impossible", "meter_high", "instrumental_conclusion",
    "instrumental_violation", "instrumental_violation_type", "instrumental_phase",
    "instrumental_coefficient",
    "seals", "last_verification_date", "mpi", "meter_ownership", "meter_model", "meter_type",
    "has_current_transformer", "has_voltage_transformer", "violations", "violation_type", "acts",
    "done_day", "co_executor", "task_report", "lat", "lng", "h3_res12", "satellites", "is_mock", "comment",
    "additional_works", "contract", "result", "seal_place", "seal_type", "seal_number",
    "seal_installed", "new_vpu_installed", "pu_lat", "pu_lng", "pu_source", "tariff_count",
    "meter_branch", "meter_serial_number", "meter_admission_result", "meter_rejection_reason", "seals_json", "final_photos",
    "norm",
]


def _extract_token(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    header_token = (request.headers.get("x-device-token") or "").strip()
    if header_token:
        return header_token
    # Для <img src> токен можно передать query-параметром (раздача фото).
    return (request.query_params.get("token") or "").strip()


async def _auth_device(request: Request, db_session: AsyncSession, sand_session) -> dict | None:
    token = _extract_token(request)
    if not token:
        return None
    dev = (await sand_session.execute(text(
        "SELECT * FROM rks_devices WHERE token = :t AND active = 1"), {"t": token})).mappings().first()
    if dev is None:
        return None
    user = (await db_session.execute(text(
        "SELECT id, full_name, staff_id, position, dept FROM users WHERE id = :uid"),
        {"uid": dev["user_id"]})).mappings().first()
    if user is None:
        return None
    return {"device": dev, "user": user}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _parse_tags(raw) -> list[str]:
    if not raw:
        return []
    try:
        tags = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        tags = str(raw)
    if not isinstance(tags, list):
        tags = str(tags).split(",")
    return [str(tag).strip() for tag in tags if str(tag).strip()]


def _phase_key(value) -> str | None:
    """'3' / '3,00' / '3ф' → '3ф', '1' → '1ф'; иначе None."""
    if value is None:
        return None
    try:
        n = float(str(value).strip().lower().replace("ф", "").replace(",", "."))
    except ValueError:
        return None
    if n == 3:
        return "3ф"
    if n == 1:
        return "1ф"
    return None


async def _ensure_report_columns(sand_session) -> None:
    """Добавляет новые колонки отчёта (финальные фото, инструментальная проверка)."""
    cols = {r[1] for r in (await sand_session.execute(text("PRAGMA table_info(rks_mobile_reports)"))).all()}
    added = False
    new_columns = {
        "final_photos": "TEXT",
        "mpi": "TEXT",
        "instrumental_violation": "TEXT",
        "instrumental_violation_type": "TEXT",
        "instrumental_phase": "TEXT",
        "instrumental_coefficient": "TEXT",
        "norm": "INTEGER",
        "bypass": "TEXT",
        "no_damage": "TEXT",
        "seals_ok": "TEXT",
        "no_access": "TEXT",
        "high_pu": "TEXT",
        "vpu_no_remote": "TEXT",
        "damage_reasons": "TEXT",
        "seal_reasons": "TEXT",
        "restore_account": "TEXT",
        "mpi_expired": "TEXT",
        "binding_incorrect": "TEXT",
        "meter_absent": "TEXT",
        "scenario_fail_reason": "TEXT",
    }
    for name, column_type in new_columns.items():
        if cols and name not in cols:
            await sand_session.execute(text(f"ALTER TABLE rks_mobile_reports ADD COLUMN {name} {column_type}"))
            added = True
    point_cols = {r[1] for r in (await sand_session.execute(text("PRAGMA table_info(rks_consumer_point)"))).all()}
    if point_cols and "transformation_coefficient" not in point_cols:
        await sand_session.execute(text(
            "ALTER TABLE rks_consumer_point ADD COLUMN transformation_coefficient TEXT"))
        added = True
    own_cols = {r[1] for r in (await sand_session.execute(text("PRAGMA table_info(owntask)"))).all()}
    for name in ("scenario_failed", "scenario_fail_reason"):
        if own_cols and name not in own_cols:
            await sand_session.execute(text(f"ALTER TABLE owntask ADD COLUMN {name} TEXT"))
            added = True
    if added:
        await sand_session.commit()


async def _ensure_photo_caption(sand_session) -> None:
    """Добавляет колонку caption в rks_mobile_photos (подпись фото: «Тариф 1» и т.п.)."""
    cols = {r[1] for r in (await sand_session.execute(
        text("PRAGMA table_info('rks_mobile_photos')"))).all()}
    if 'caption' not in cols:
        await sand_session.execute(text("ALTER TABLE rks_mobile_photos ADD COLUMN caption TEXT"))
        await sand_session.commit()


@post("/rks/enroll-code", guards=[require_auth])
async def api_rks_enroll_code(request: Request, db_session: AsyncSession,
                              data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    user = await get_current_user(request, db_session)
    if not user:
        raise NotAuthorizedException()

    user_id = data.get("user_id")
    if not user_id:
        return Response(content=json.dumps({"error": "Не указан сотрудник"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    target = (await db_session.execute(text(
        "SELECT id, full_name, dept FROM users WHERE id = :uid"), {"uid": user_id})).mappings().first()
    if target is None:
        return Response(content=json.dumps({"error": "Сотрудник не найден"}, ensure_ascii=False),
                        media_type="application/json", status_code=404)

    # Право выдачи: админ/специалист (любой отдел) или сотрудник своего отдела.
    if user.effective_role not in ADMIN_ROLES and target["dept"] != user.dept:
        raise NotAuthorizedException()

    code = secrets.token_hex(3).upper()
    expires_at = (datetime.now() + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
    async with sand_session_factory() as sand_session:
        await sand_session.execute(text(
            "INSERT INTO rks_enrollments (code, user_id, created_at, expires_at, used) "
            "VALUES (:code, :user_id, :created_at, :expires_at, 0)"),
            {"code": code, "user_id": user_id, "created_at": _now(), "expires_at": expires_at})
        await sand_session.commit()

    return Response(content=json.dumps(
        {"code": code, "expires_at": expires_at, "full_name": target["full_name"]}, ensure_ascii=False),
        media_type="application/json")


@post("/m/1/enroll")
async def api_m_enroll(request: Request, db_session: AsyncSession,
                       data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    """Привязка/перепривязка устройства по коду из бэкофиса.

    - новое устройство → создаём запись;
    - устройство было отвязано (active=0) → переиспользуем запись под нового сотрудника;
    - устройство активно и принадлежит другому → 409, развязка только в бэкофисе;
    - устройство активно и то же сотрудник → ротация токена (идемпотентный повтор).
    """
    code = (data.get("code") or "").strip().upper()
    device_id = (data.get("device_id") or "").strip()
    platform = (data.get("platform") or "").strip()
    app_version = (data.get("app_version") or "").strip()
    current_token = _extract_token(request)
    if not code or not device_id:
        return Response(content=json.dumps({"error": "Код и device_id обязательны"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    async with sand_session_factory() as sand_session:
        enr = (await sand_session.execute(text(
            "SELECT * FROM rks_enrollments WHERE code = :c"), {"c": code})).mappings().first()
        if enr is None or enr["used"] or (enr["expires_at"] and enr["expires_at"] < _now()):
            return Response(content=json.dumps({"error": "Код недействителен или истёк"}, ensure_ascii=False),
                            media_type="application/json", status_code=400)

        existing = (await sand_session.execute(text(
            "SELECT * FROM rks_devices WHERE device_id = :d"), {"d": device_id})).mappings().first()

        now = _now()
        token = secrets.token_urlsafe(32)
        rebound = False
        old_user_id = None

        if existing is not None and existing["active"]:
            old_user_id = existing["user_id"]
            same_user = existing["user_id"] == enr["user_id"]
            # Перепривязку инициирует само устройство (кнопка в шапке) — в запросе
            # приходит его действующий токен. Чужой код без токена не пускаем.
            owns_device = bool(current_token) and current_token == existing["token"]
            if not same_user and not owns_device:
                owner = (await db_session.execute(text(
                    "SELECT full_name FROM users WHERE id = :uid"),
                    {"uid": existing["user_id"]})).mappings().first()
                owner_name = owner["full_name"] if owner else "другому сотруднику"
                return Response(content=json.dumps(
                    {"error": f"Устройство уже привязано к {owner_name}. Отвяжите его в бэкофисе.",
                     "bound": True}, ensure_ascii=False),
                    media_type="application/json", status_code=409)
            rebound = not same_user
            await sand_session.execute(text(
                "UPDATE rks_devices SET user_id = :uid, token = :t, platform = :p, app_version = :a, "
                "last_seen_at = :ts WHERE id = :id"),
                {"uid": enr["user_id"], "t": token, "p": platform, "a": app_version,
                 "ts": now, "id": existing["id"]})
        elif existing is not None:
            # Отвязанное устройство: передаём другому сотруднику / возвращаем тому же.
            rebound = existing["user_id"] != enr["user_id"]
            await sand_session.execute(text(
                "UPDATE rks_devices SET user_id = :uid, token = :t, platform = :p, app_version = :a, "
                "created_at = :ts, last_seen_at = :ts, active = 1 WHERE id = :id"),
                {"uid": enr["user_id"], "t": token, "p": platform, "a": app_version,
                 "ts": now, "id": existing["id"]})
        else:
            await sand_session.execute(text(
                "INSERT INTO rks_devices (user_id, device_id, token, platform, app_version, created_at, last_seen_at, active) "
                "VALUES (:user_id, :device_id, :token, :platform, :app_version, :created_at, :last_seen_at, 1)"),
                {"user_id": enr["user_id"], "device_id": device_id, "token": token,
                 "platform": platform, "app_version": app_version,
                 "created_at": now, "last_seen_at": now})

        await sand_session.execute(text(
            "UPDATE rks_enrollments SET used = 1, used_at = :ts WHERE id = :id"),
            {"ts": now, "id": enr["id"]})
        await sand_session.execute(text(
            "INSERT INTO rks_event_log (device_id, event_type, payload, created_at) "
            "VALUES (:device_id, 'enroll', :payload, :created_at)"),
            {"device_id": device_id,
             "payload": json.dumps({"user_id": enr["user_id"], "from_user_id": old_user_id,
                                    "rebind": rebound}, ensure_ascii=False),
             "created_at": now})
        await sand_session.commit()

    user = (await db_session.execute(text(
        "SELECT full_name, staff_id FROM users WHERE id = :uid"), {"uid": enr["user_id"]})).mappings().first()
    return Response(content=json.dumps(
        {"token": token, "user": {"full_name": user["full_name"], "staff_id": user["staff_id"]}}, ensure_ascii=False),
        media_type="application/json")


@post("/m/1/logout")
async def api_m_logout(request: Request, db_session: AsyncSession) -> Response:
    """Выход: деактивирует устройство на сервере (токен перестаёт работать)."""
    async with sand_session_factory() as sand_session:
        auth = await _auth_device(request, db_session, sand_session)
        if auth is None:
            return Response(content=json.dumps({"error": "Не авторизовано"}, ensure_ascii=False),
                            media_type="application/json", status_code=401)
        now = _now()
        await sand_session.execute(text(
            "UPDATE rks_devices SET active = 0, last_seen_at = :ts WHERE id = :id"),
            {"ts": now, "id": auth["device"]["id"]})
        await sand_session.execute(text(
            "INSERT INTO rks_event_log (device_id, event_type, payload, created_at) "
            "VALUES (:device_id, 'logout', :payload, :created_at)"),
            {"device_id": auth["device"]["device_id"], "payload": "{}", "created_at": now})
        await sand_session.commit()
    return Response(content=json.dumps({"success": True}, ensure_ascii=False),
                    media_type="application/json")

async def _ensure_own_assignees(sand_session) -> None:
    await sand_session.execute(text(
        "CREATE TABLE IF NOT EXISTS owntask_assignees ("
        "task_number TEXT NOT NULL, assignee TEXT NOT NULL, assigned_at TEXT, "
        "PRIMARY KEY (task_number, assignee))"
    ))


async def _own_assigned(sand_session, task_number: str, full_name: str) -> bool:
    return bool((await sand_session.execute(text(
        "SELECT 1 FROM owntask_assignees WHERE task_number = :tn AND assignee = :fn"),
        {"tn": task_number, "fn": full_name})).scalar())


@get("/m/1/sync")
async def api_m_sync(request: Request, db_session: AsyncSession) -> Response:
    async with sand_session_factory() as sand_session:
        auth = await _auth_device(request, db_session, sand_session)
        if auth is None:
            return Response(content=json.dumps({"error": "Не авторизовано"}, ensure_ascii=False),
                            media_type="application/json", status_code=401)
        await ensure_rks_upload_schema(sand_session)
        full_name = auth["user"]["full_name"]
        position = (auth["user"].get("position") or "").strip()
        dept = (auth["user"].get("dept") or "").strip()
        # Исполнители видят ТОЛЬКО свои задания; оператор/начальник/специалист — всё отделение.
        worker_positions = FIELD_WORKER_POSITIONS
        is_own_only = position in worker_positions
        if is_own_only or not dept:
            own_where = ("EXISTS (SELECT 1 FROM owntask_assignees a "
                         "WHERE a.task_number = o.task_number AND a.assignee = :fn)")
            own_params = {"fn": full_name}
        else:
            dept_prefix = dept.split()[0].capitalize() + "%"
            own_where = "o.department LIKE :dept_prefix"
            own_params = {"dept_prefix": dept_prefix}
        await _ensure_own_assignees(sand_session)

        # РКС: Всеволожское+Сертоловское — одно отделение. Начальники/операторы видят
        # весь объём (обоих отделений), работники — только назначенное им (как везде).
        rks_worker_depts = ("Всеволожское отделение", "Сертоловское отделение")
        is_rks_manager = position not in worker_positions
        if is_rks_manager and dept:
            if any(dept.startswith(d) for d in rks_worker_depts):
                dept_likes = ("Всеволожское%", "Сертоловское%")
            else:
                dept_likes = (dept.split()[0].capitalize() + "%",)
            dept_names: list[str] = []
            for like in dept_likes:
                dept_names += [r["full_name"] for r in (await db_session.execute(text(
                    "SELECT full_name FROM users WHERE dept LIKE :dp"), {"dp": like})).mappings().all()]
            if dept_names:
                in_sql = ", ".join(f":rn{i}" for i in range(len(dept_names)))
                rks_where = (f"t.task_number IN (SELECT task_number FROM rks_task_assignees "
                             f"WHERE assignee IN ({in_sql}))")
                rks_params = {f"rn{i}": n for i, n in enumerate(dept_names)}
            else:
                rks_where = "1=0"
                rks_params = {}
        else:
            rks_where = "t.task_number IN (SELECT task_number FROM rks_task_assignees WHERE assignee = :fn)"
            rks_params = {"fn": full_name}

        rows = (await sand_session.execute(text(
            "SELECT t.*, p.meter_serial, p.address, p.meter_model, p.phase, p.admin_district, p.lat, p.lng, p.coord_source, "
            "c.consumer_name, c.contract_number, c.energy_object_code, c.fl_yul, c.phone, "
            "(SELECT r.result FROM rks_mobile_reports r WHERE r.task_number = t.task_number "
            " ORDER BY r.submitted_at DESC LIMIT 1) AS last_result, "
            "(SELECT COUNT(*) FROM rks_mobile_reports r WHERE r.task_number = t.task_number "
            " AND r.result = 'недопуск') AS nedopusk_count "
            "FROM rks_task t "
            "JOIN rks_consumer_point p ON p.id = t.point_id "
            "JOIN rks_consumer c ON c.id = p.consumer_id "
            "WHERE " + rks_where + " "
            "AND t.status IN (:st1, :st2, :st3) ORDER BY t.id"),
            {**rks_params, "st1": STATUS_ASSIGNED, "st2": STATUS_MP, "st3": STATUS_IN_WORK})).mappings().all()

        assigned_tns = [r["task_number"] for r in rows if r["status"] == STATUS_ASSIGNED]
        if assigned_tns:
            names = ", ".join(f":tn{i}" for i in range(len(assigned_tns)))
            params = {f"tn{i}": tn for i, tn in enumerate(assigned_tns)}
            await sand_session.execute(text(
                f"UPDATE rks_task SET status = :st WHERE task_number IN ({names})"),
                {"st": STATUS_MP, **params})

        own_rows = (await sand_session.execute(text(
            "SELECT o.*, "
            "(SELECT r.result FROM rks_mobile_reports r WHERE r.task_number = o.task_number "
            " ORDER BY r.submitted_at DESC LIMIT 1) AS last_result, "
            "(SELECT COUNT(*) FROM rks_mobile_reports r WHERE r.task_number = o.task_number "
            " AND r.result = 'недопуск') AS nedopusk_count "
            "FROM owntask o WHERE " + own_where + " "
            "AND o.status IN ('Назначено', 'В работе') "
            "ORDER BY o.id"), own_params)).mappings().all()

        await sand_session.execute(text(
            "UPDATE rks_devices SET last_seen_at = :ts WHERE id = :id"),
            {"ts": _now(), "id": auth["device"]["id"]})
        await sand_session.commit()

        # Справочники мобильного отчёта (sand.db).
        dicts = {}
        for kind in DICT_KINDS:
            dicts[kind] = [dict(r) for r in (await sand_session.execute(text(
                "SELECT code, title, parent_code FROM rks_dict WHERE kind = :k ORDER BY id"),
                {"k": kind})).mappings().all()]

    # Нормативы — work_catalog (mytra.db): база по виду работ + допработы + Алькор.
    # RKS-работы = работы РЛЭ (ПСК — на вырост, не учитываем).
    base_by_short = {r["short"]: (r["norm"] or 0) for r in (await db_session.execute(text(
        "SELECT short, norm FROM work_catalog WHERE kind = 'base' AND customer = 'РЛЭ'"))).mappings().all()}
    extra_by_key = {r["short"] or r["title"]: r for r in (await db_session.execute(text(
        "SELECT short, title, norm, kind FROM work_catalog WHERE kind IN ('additional', 'replacement')"))).mappings().all()}

    alcor = 5
    alcor_row = (await db_session.execute(text(
        "SELECT norm FROM work_catalog WHERE short = :t LIMIT 1"), {"t": ALCOR_TITLE})).mappings().first()
    if alcor_row and alcor_row["norm"] is not None:
        alcor = alcor_row["norm"]

    for item in dicts.get("additional_work", []):
        row = extra_by_key.get(item["code"])
        item["norm"] = (row["norm"] or 0) if row else 0
        item["kind"] = row["kind"] if row else None

    # Доп. тарифы за синие бары: id 69–73 (норма 1) + id 36 для «Некорректной привязки».
    bar_norm_rows = (await db_session.execute(text(
        "SELECT id, norm FROM work_catalog WHERE id IN (36, 69, 70, 71, 72, 73)"))).mappings().all()
    bar_norm_by_id = {r["id"]: (r["norm"] or 0) for r in bar_norm_rows}
    mpi_expired_row = (await db_session.execute(text(
        "SELECT norm FROM work_catalog WHERE short = :s AND kind = 'additional' LIMIT 1"),
        {"s": "Вышел срок МПИ"})).mappings().first()
    bar_norms = {
        "mkd": bar_norm_by_id.get(69, 1),
        "in_operation": bar_norm_by_id.get(70, 1),
        "domestic": bar_norm_by_id.get(71, 1),
        "perimeter": bar_norm_by_id.get(72, 1),
        "restore_account": bar_norm_by_id.get(73, 1),
        "mpi_expired": (mpi_expired_row["norm"] if mpi_expired_row and mpi_expired_row["norm"] is not None else 2),
        "binding_incorrect": bar_norm_by_id.get(36, 15),
    }

    # Замещающий тариф «Сезонное использование» — из work_catalog, с безопасным
    # фолбэком 5 для устройств, пока миграция на прод ещё не применена.
    seasonal_row = (await db_session.execute(text(
        "SELECT norm, planned FROM work_catalog "
        "WHERE kind = 'replacement' AND detail = :detail "
        "AND (customer = 'РЛЭ' OR customer IS NULL) "
        "ORDER BY CASE WHEN customer = 'РЛЭ' THEN 0 ELSE 1 END, id LIMIT 1"),
        {"detail": "Сезонное использование"})).mappings().first()
    seasonal_norm = (seasonal_row["norm"] if seasonal_row and seasonal_row["norm"] is not None else 5)
    seasonal_norm_planned = (
        seasonal_row["planned"] if seasonal_row and seasonal_row["planned"] is not None else seasonal_norm
    )

    model_rows = (await db_session.execute(text(
        "SELECT meter_model, phase FROM meter_model_phase ORDER BY meter_model"))).mappings().all()
    models = [{"model": r["meter_model"], "phase": r["phase"]} for r in model_rows]
    model_phase = {
        (r["meter_model"] or "").strip().lower(): _phase_key(r["phase"])
        for r in model_rows if r["meter_model"] and _phase_key(r["phase"])
    }

    def task_phase(row) -> str | None:
        return _phase_key(row["phase"]) or model_phase.get((row["meter_model"] or "").strip().lower())

    tasks = [{
        "task_number": r["task_number"], "task_source": "rks", "work_type": r["work_type"],
        "customer": r["customer"] or "РЛЭ",
        "task_type": r["task_type"], "phase": task_phase(r),
        "due_date": r["due_date"], "status": r["status"],
        "subscriber_name": r["consumer_name"], "address": r["address"],
        "admin_district": r["admin_district"], "lat": r["lat"], "lng": r["lng"],
        "coord_source": r["coord_source"],
        "meter_serial": r["meter_serial"], "meter_model": r["meter_model"],
        "tariff_count": None, "meter_installation_place": None, "meter_high": None,
        "readings_impossible": None, "instrumental_conclusion": None, "department": None,
        "seal_number": None,
        "contract_number": r["contract_number"], "energy_object_code": r["energy_object_code"], "fl_yul": r["fl_yul"], "phone": r["phone"],
        "last_result": r["last_result"], "nedopusk_count": r["nedopusk_count"],
        "letter_number": r["letter_number"], "note": r["note"],
        "task_text": r["task_text"] if "task_text" in r else None,
        "planned_at": r["planned_at"] if "planned_at" in r else None,
        "planned_end": planned_end(
            r["planned_at"] if "planned_at" in r else None,
            r["work_type"],
        ),
        "tags": _parse_tags(r["tag"] if "tag" in r else None),
        "norm": base_by_short.get(resolve_short(r["work_type"], r["task_type"], task_phase(r)), 0),
    } for r in rows]

    for r in own_rows:
        try:
            tags = json.loads(r["tag"]) if r["tag"] else []
            if not isinstance(tags, list):
                tags = [str(tags)]
        except Exception:
            tags = [x.strip() for x in str(r["tag"] or "").split(",") if x.strip()]
        tags = [str(t).strip() for t in tags if str(t).strip()]
        tasks.append({
            "task_number": r["task_number"], "task_source": "own", "work_type": r["work_type"], "customer": "РЛЭ",
            "task_type": r["task_type"], "phase": task_phase(r),
            "due_date": r["due_date"], "status": r["status"],
            "subscriber_name": r["consumer_name"], "address": r["address"],
            "admin_district": r["settlement"] or r["district"],
            "lat": r["lat"], "lng": r["lng"], "coord_source": r["coord_source"],
            "meter_serial": r["meter_serial"], "meter_model": r["meter_model"],
            "seal_number": r["seal_number"], "seal_place": r["seal_place"], "tariff_count": r["tariff_count"],
            "contract_number": r["contract_number"], "energy_object_code": r["contract_number"], "fl_yul": r["fl_yul"], "phone": r["phone_mobile"] or r["phone_notify"],
            "last_result": r["last_result"], "nedopusk_count": r["nedopusk_count"],
            "letter_number": r["note"], "note": r["note"],
            "tags": tags,
            "norm": base_by_short.get(resolve_short(r["work_type"], r["task_type"], task_phase(r)), 0),
        })

    workers = []
    if dept:
        position_sql = ", ".join(f":wp{i}" for i in range(len(FIELD_WORKER_POSITIONS)))
        position_params = {f"wp{i}": p for i, p in enumerate(FIELD_WORKER_POSITIONS)}
        worker_rows = (await db_session.execute(text(
            f"SELECT id, full_name, staff_id, position, dept FROM users "
            f"WHERE dept = :dept AND id != :uid AND position IN ({position_sql}) "
            f"AND role IS NOT NULL AND TRIM(role) != '' "
            f"ORDER BY full_name"),
            {"dept": dept, "uid": auth["user"]["id"], **position_params})).mappings().all()
        workers = [dict(r) for r in worker_rows]

    return Response(content=json.dumps(
        {"tasks": tasks, "dicts": dicts, "alcor": alcor,
         "models": models, "workers": workers, "bar_norms": bar_norms,
         "seasonal_norm": seasonal_norm, "seasonal_norm_planned": seasonal_norm_planned,
         "base_works": [{"short": k, "norm": v} for k, v in base_by_short.items()]},
        ensure_ascii=False),
        media_type="application/json")


async def _run_transcode(task_number: str, report_id: str) -> None:
    try:
        async with sand_session_factory() as s:
            await _transcode_photos_to_avif(s, task_number, report_id)
    except Exception:
        return


async def _transcode_photos_to_avif(sand_session, task_number: str, report_id: str) -> None:
    """Перекодирует фото отчёта в AVIF (хранение/обучение), обновляя path. Ошибки глотаем."""
    try:
        from PIL import Image
        import pillow_avif  # noqa: F401
    except Exception:
        return
    try:
        rows = (await sand_session.execute(text(
            "SELECT id, path FROM rks_mobile_photos WHERE task_number = :tn AND report_id = :rid"),
            {"tn": task_number, "rid": report_id})).mappings().all()
        base = Path(PHOTOS_DIR).resolve()
        for r in rows:
            fp = (base / (r["path"] or "")).resolve()
            if not fp.is_file() or fp.suffix.lower() == ".avif":
                continue
            try:
                img = Image.open(fp).convert("RGB")
                avif = fp.with_suffix(".avif")
                img.save(avif, "AVIF", quality=65)
                rel = str(avif.relative_to(base)).replace("\\", "/")
                await sand_session.execute(text(
                    "UPDATE rks_mobile_photos SET path = :p WHERE id = :id"),
                    {"p": rel, "id": r["id"]})
                fp.unlink(missing_ok=True)
            except Exception:
                continue
        await sand_session.commit()
    except Exception:
        return


@post("/m/1/reports")
async def api_m_reports(request: Request, db_session: AsyncSession,
                        data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    client_op_id = (data.get("client_op_id") or "").strip()
    task_number = (data.get("task_number") or "").strip()
    if not client_op_id or not task_number:
        return Response(content=json.dumps({"error": "client_op_id и task_number обязательны"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    async with sand_session_factory() as sand_session:
        auth = await _auth_device(request, db_session, sand_session)
        if auth is None:
            return Response(content=json.dumps({"error": "Не авторизовано"}, ensure_ascii=False),
                            media_type="application/json", status_code=401)
        await _ensure_own_assignees(sand_session)

        # Guard: не даём поздним/чужим отчётам закрывать или откатывать задание.
        task_row = (await sand_session.execute(text(
            "SELECT t.status, t.reestr_number, t.work_type, t.task_type, p.phase "
            "FROM rks_task t LEFT JOIN rks_consumer_point p ON p.id = t.point_id "
            "WHERE t.task_number = :tn"),
            {"tn": task_number})).mappings().first()
        own_task = None
        if task_row is None:
            own_task = (await sand_session.execute(text(
                "SELECT status, assignee, reestr_number, work_type, task_type, phase "
                "FROM owntask WHERE task_number = :tn"),
                {"tn": task_number})).mappings().first()
            if own_task is None:
                return Response(content=json.dumps({"error": "Задание не найдено", "closed": True}, ensure_ascii=False),
                                media_type="application/json", status_code=404)
            if own_task["status"] in ("Выполнено", "Отправлено") or (own_task["reestr_number"] or "").strip():
                return Response(content=json.dumps({"error": "Задание уже выполнено, отправлено или в реестре", "closed": True}, ensure_ascii=False),
                                media_type="application/json", status_code=409)
            if not await _own_assigned(sand_session, task_number, auth["user"]["full_name"]):
                return Response(content=json.dumps({"error": "Задание передано другому исполнителю", "closed": True}, ensure_ascii=False),
                                media_type="application/json", status_code=409)
        else:
            if task_row["status"] in (STATUS_DONE, STATUS_SENT) or (task_row["reestr_number"] or "").strip():
                return Response(content=json.dumps({"error": "Задание уже выполнено, отправлено или в реестре", "closed": True}, ensure_ascii=False),
                                media_type="application/json", status_code=409)
            # Работник должен быть в наборе исполнителей задания.
            is_assigned = (await sand_session.execute(text(
                "SELECT 1 FROM rks_task_assignees WHERE task_number = :tn AND assignee = :fn"),
                {"tn": task_number, "fn": auth["user"]["full_name"]})).scalar()
            if not is_assigned:
                return Response(content=json.dumps({"error": "Задание передано другому исполнителю", "closed": True}, ensure_ascii=False),
                                media_type="application/json", status_code=409)

        dup = (await sand_session.execute(text(
            "SELECT client_op_id FROM rks_mobile_reports WHERE client_op_id = :cid"),
            {"cid": client_op_id})).mappings().first()
        if dup is not None:
            return Response(content=json.dumps({"success": True, "duplicate": True}, ensure_ascii=False),
                            media_type="application/json")

        await _ensure_report_columns(sand_session)
        fields = {k: data.get(k) for k in REPORT_FIELDS}
        task_meta = own_task if own_task is not None else task_row
        fields["task_report"] = normalize_report_work_type(
            fields.get("task_report"), task_meta["work_type"], task_meta["task_type"],
            task_meta["phase"], data.get("network_object_type"),
        )
        columns = ["client_op_id", "device_id", "task_number", "created_at", "submitted_at"] + REPORT_FIELDS
        placeholders = ", ".join(f":{c}" for c in columns)
        values = {"client_op_id": client_op_id, "device_id": auth["device"]["device_id"],
                  "task_number": task_number, "created_at": _now(), "submitted_at": _now()}
        values.update(fields)
        await sand_session.execute(text(
            f"INSERT INTO rks_mobile_reports ({', '.join(columns)}) VALUES ({placeholders})"), values)

        report_status = (data.get("status") or "").strip()
        new_task_status = STATUS_DONE if report_status == "выполнено" else STATUS_IN_WORK
        if own_task is not None:
            sets = "status = :st, updated_at = :ts"
            params = {"st": "Выполнено" if report_status == "выполнено" else "В работе",
                      "ts": _now(), "tn": task_number}
            if "meter_high" in data:
                sets += ", meter_high = :mh"
                params["mh"] = (data.get("meter_high") or "").strip() or None
            scenario_reason = (data.get("scenario_fail_reason") or "").strip() or None
            sets += ", scenario_failed = :sf, scenario_fail_reason = :sfr"
            params["sf"] = "да" if scenario_reason else None
            params["sfr"] = scenario_reason
            await sand_session.execute(text(
                f"UPDATE owntask SET {sets} WHERE task_number = :tn"), params)
        else:
            await sand_session.execute(text(
                "UPDATE rks_task SET status = :st WHERE task_number = :tn"),
                {"st": new_task_status, "tn": task_number})

        if report_status == "выполнено":
            await collapse_completed_assignees(
                sand_session,
                task_number,
                auth["user"]["full_name"],
                "own" if own_task is not None else "rks",
            )

        # Коэффициент трансформации тока — характеристика точки учёта. Если в
        # отчёте он указан, запоминаем его для следующих периодов и выгрузок.
        coeff = (data.get("instrumental_coefficient") or "").strip()
        if coeff and own_task is None:
            await sand_session.execute(text(
                "UPDATE rks_consumer_point SET transformation_coefficient = :coeff "
                "WHERE id = (SELECT point_id FROM rks_task WHERE task_number = :tn)"),
                {"coeff": coeff, "tn": task_number})

        # Место ПУ, уточнённое исполнителем в отчёте, сразу становится актуальной
        # привязкой точки (даже если отчёт — недопуск; задание остаётся в работе).
        pu_lat = data.get("pu_lat")
        pu_lng = data.get("pu_lng")
        if pu_lat is not None and pu_lng is not None and not task_number.startswith('T26-'):
            if own_task is not None:
                await sand_session.execute(text(
                    "UPDATE owntask SET lat = :lat, lng = :lng, coord_source = 'report', "
                    "coord_updated_at = :ts WHERE task_number = :tn"),
                    {"lat": pu_lat, "lng": pu_lng, "ts": _now(), "tn": task_number})
            else:
                await sand_session.execute(text(
                    "UPDATE rks_consumer_point SET lat = :lat, lng = :lng, coord_source = 'report', "
                    "coord_updated_at = :ts WHERE id = (SELECT point_id FROM rks_task WHERE task_number = :tn)"),
                    {"lat": pu_lat, "lng": pu_lng, "ts": _now(), "tn": task_number})

        await sand_session.execute(text(
            "INSERT INTO rks_event_log (device_id, event_type, payload, created_at) "
            "VALUES (:device_id, 'report', :payload, :created_at)"),
            {"device_id": auth["device"]["device_id"],
             "payload": json.dumps({"client_op_id": client_op_id, "task_number": task_number}, ensure_ascii=False),
             "created_at": _now()})
        await sand_session.commit()
        asyncio.create_task(_run_transcode(task_number, client_op_id))

    return Response(content=json.dumps({"success": True}, ensure_ascii=False),
                    media_type="application/json")


@post("/m/1/photos")
async def api_m_photos(request: Request, db_session: AsyncSession) -> Response:
    form = await request.form()
    client_op_id = (str(form.get("client_op_id") or "")).strip()
    task_number = (str(form.get("task_number") or "")).strip()
    photo_type = (str(form.get("photo_type") or "")).strip() or "general"
    caption = (str(form.get("caption") or "")).strip()
    file = form.get("file")
    if not client_op_id or file is None:
        return Response(content=json.dumps({"error": "client_op_id и file обязательны"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    content = await file.read()
    sha = hashlib.sha256(content).hexdigest()

    async with sand_session_factory() as sand_session:
        auth = await _auth_device(request, db_session, sand_session)
        if auth is None:
            return Response(content=json.dumps({"error": "Не авторизовано"}, ensure_ascii=False),
                            media_type="application/json", status_code=401)

        rel_dir = os.path.join(task_number, client_op_id) if task_number else client_op_id
        abs_dir = os.path.join(PHOTOS_DIR, rel_dir)
        os.makedirs(abs_dir, exist_ok=True)
        ctype = (file.content_type or "").lower()
        ext = "webp" if "webp" in ctype else "jpg"
        filename = f"{sha}.{ext}"
        path = os.path.join(rel_dir, filename)
        with open(os.path.join(abs_dir, filename), "wb") as f:
            f.write(content)

        await _ensure_photo_caption(sand_session)
        ins = await sand_session.execute(text(
            "INSERT INTO rks_mobile_photos (report_id, task_number, photo_type, caption, path, sha256, created_at) "
            "VALUES (:report_id, :task_number, :photo_type, :caption, :path, :sha256, :created_at)"),
            {"report_id": client_op_id, "task_number": task_number, "photo_type": photo_type,
             "caption": caption or None, "path": path, "sha256": sha, "created_at": _now()})
        photo_id = ins.lastrowid
        await sand_session.commit()

    return Response(content=json.dumps(
        {"success": True, "sha256": sha, "id": photo_id,
         "url": f"/api/m/1/photos/{photo_id}"}, ensure_ascii=False),
        media_type="application/json")


@post("/m/1/return")
async def api_m_return(request: Request, db_session: AsyncSession,
                       data: dict = Body(media_type=RequestEncodingType.JSON)) -> Response:
    task_number = (data.get("task_number") or "").strip()
    reason = (data.get("reason") or "").strip()
    if not task_number or not reason:
        return Response(content=json.dumps({"error": "task_number и reason обязательны"}, ensure_ascii=False),
                        media_type="application/json", status_code=400)

    async with sand_session_factory() as sand_session:
        auth = await _auth_device(request, db_session, sand_session)
        if auth is None:
            return Response(content=json.dumps({"error": "Не авторизовано"}, ensure_ascii=False),
                            media_type="application/json", status_code=401)
        full_name = auth["user"]["full_name"]
        owned = (await sand_session.execute(text(
            "SELECT task_number FROM rks_task WHERE task_number = :tn AND assignee = :fn"),
            {"tn": task_number, "fn": full_name})).mappings().first()
        if owned is None:
            return Response(content=json.dumps({"error": "Задание не найдено или уже не за вами"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)
        await sand_session.execute(text(
            "UPDATE rks_task SET status = :st, assignee = NULL WHERE task_number = :tn"),
            {"st": STATUS_CREATED, "tn": task_number})
        await sand_session.execute(text(
            "INSERT INTO rks_event_log (device_id, event_type, payload, created_at) "
            "VALUES (:device_id, 'return', :payload, :created_at)"),
            {"device_id": auth["device"]["device_id"],
             "payload": json.dumps({"task_number": task_number, "reason": reason}, ensure_ascii=False),
             "created_at": _now()})
        await sand_session.commit()

    return Response(content=json.dumps({"success": True}, ensure_ascii=False),
                    media_type="application/json")


@get("/mytrago/workers", guards=[require_auth])
async def api_mytrago_workers(request: Request, db_session: AsyncSession) -> Response:
    user = await get_current_user(request, db_session)
    if not user:
        raise NotAuthorizedException()
    if user.effective_role in ADMIN_ROLES:
        rows = (await db_session.execute(text(
            "SELECT id, full_name, staff_id, position, dept, locale FROM users "
            "ORDER BY dept, full_name"))).mappings().all()
    else:
        rows = (await db_session.execute(text(
            "SELECT id, full_name, staff_id, position, dept, locale FROM users "
            "WHERE dept = :dept ORDER BY dept, full_name"),
            {"dept": user.dept})).mappings().all()
    return Response(content=json.dumps({"workers": [dict(r) for r in rows]}, ensure_ascii=False),
                    media_type="application/json")


def _can_manage_devices(user, target_dept: str | None) -> bool:
    """Админ/специалист — любое устройство; остальные — только своё отделение."""
    return user.effective_role in ADMIN_ROLES or (target_dept is not None and target_dept == user.dept)


@get("/rks/devices", guards=[require_auth])
async def api_rks_devices(request: Request, db_session: AsyncSession) -> Response:
    """Привязанные устройства для раздела MytraGo."""
    user = await get_current_user(request, db_session)
    if not user:
        raise NotAuthorizedException()

    async with sand_session_factory() as sand_session:
        devices = (await sand_session.execute(text(
            "SELECT * FROM rks_devices ORDER BY COALESCE(last_seen_at, created_at) DESC"))).mappings().all()

    user_ids = sorted({d["user_id"] for d in devices if d["user_id"] is not None})
    users: dict[int, dict] = {}
    if user_ids:
        names = ", ".join(f":u{i}" for i in range(len(user_ids)))
        params = {f"u{i}": uid for i, uid in enumerate(user_ids)}
        rows = (await db_session.execute(text(
            f"SELECT id, full_name, staff_id, dept FROM users WHERE id IN ({names})"), params)).mappings().all()
        users = {r["id"]: dict(r) for r in rows}

    out = []
    for d in devices:
        u = users.get(d["user_id"])
        if not _can_manage_devices(user, u["dept"] if u else None):
            continue
        out.append({
            "id": d["id"],
            "user_id": d["user_id"],
            "full_name": u["full_name"] if u else None,
            "staff_id": u["staff_id"] if u else None,
            "dept": u["dept"] if u else None,
            "device_id": d["device_id"],
            "platform": d["platform"],
            "app_version": d["app_version"],
            "created_at": d["created_at"],
            "last_seen_at": d["last_seen_at"],
            "active": d["active"],
        })

    return Response(content=json.dumps({"devices": out}, ensure_ascii=False),
                    media_type="application/json")


@post("/rks/devices/{device_pk:int}/unbind", guards=[require_auth])
async def api_rks_unbind(request: Request, db_session: AsyncSession, device_pk: int) -> Response:
    """Отвязка устройства: потерян телефон или сотрудник уволился."""
    user = await get_current_user(request, db_session)
    if not user:
        raise NotAuthorizedException()

    async with sand_session_factory() as sand_session:
        dev = (await sand_session.execute(text(
            "SELECT * FROM rks_devices WHERE id = :id"), {"id": device_pk})).mappings().first()
        if dev is None:
            return Response(content=json.dumps({"error": "Устройство не найдено"}, ensure_ascii=False),
                            media_type="application/json", status_code=404)

        target = (await db_session.execute(text(
            "SELECT dept FROM users WHERE id = :uid"), {"uid": dev["user_id"]})).mappings().first()
        if not _can_manage_devices(user, target["dept"] if target else None):
            raise NotAuthorizedException()

        now = _now()
        await sand_session.execute(text(
            "UPDATE rks_devices SET active = 0, last_seen_at = :ts WHERE id = :id"),
            {"ts": now, "id": device_pk})
        await sand_session.execute(text(
            "INSERT INTO rks_event_log (device_id, event_type, payload, created_at) "
            "VALUES (:device_id, 'unbind', :payload, :created_at)"),
            {"device_id": dev["device_id"], "payload": json.dumps({"by_user_id": user.id}, ensure_ascii=False),
             "created_at": now})
        await sand_session.commit()

    return Response(content=json.dumps({"success": True}, ensure_ascii=False),
                    media_type="application/json")


@get("/m/1/tasks/{task_number:str}/report")
async def api_m_task_report(request: Request, task_number: str, db_session: AsyncSession) -> Response:
    async with sand_session_factory() as sand_session:
        auth = await _auth_device(request, db_session, sand_session)
        if auth is None:
            return Response(content=json.dumps({"error": "Не авторизовано"}, ensure_ascii=False),
                            media_type="application/json", status_code=401)
        row = (await sand_session.execute(text(
            "SELECT * FROM rks_mobile_reports WHERE task_number = :tn "
            "ORDER BY submitted_at DESC, rowid DESC LIMIT 1"), {"tn": task_number})).mappings().first()
    if not row:
        return Response(content=json.dumps({"report": None}, ensure_ascii=False),
                        media_type="application/json")
    report = {}
    for key, value in dict(row).items():
        report[key] = value.isoformat() if hasattr(value, "isoformat") else value
    return Response(content=json.dumps({"report": report}, ensure_ascii=False),
                    media_type="application/json")


@get("/m/1/tasks/{task_number:str}/photos")
async def api_m_task_photos(request: Request, task_number: str, db_session: AsyncSession) -> Response:
    async with sand_session_factory() as sand_session:
        auth = await _auth_device(request, db_session, sand_session)
        if auth is None:
            return Response(content=json.dumps({"error": "Не авторизовано"}, ensure_ascii=False),
                            media_type="application/json", status_code=401)
        await _ensure_photo_caption(sand_session)
        rows = (await sand_session.execute(text(
            "SELECT id, photo_type, caption, width, height, created_at, sha256 "
            "FROM rks_mobile_photos WHERE task_number = :tn ORDER BY id"), {"tn": task_number})).mappings().all()
    photos = [{
        "id": r["id"], "photo_type": r["photo_type"], "caption": r["caption"], "width": r["width"],
        "height": r["height"], "created_at": r["created_at"],
        "url": f"/api/m/1/photos/{r['id']}",
    } for r in rows]
    return Response(content=json.dumps({"photos": photos}, ensure_ascii=False),
                    media_type="application/json")


@get("/m/1/photos/{photo_id:int}")
async def api_m_photo(request: Request, photo_id: int, db_session: AsyncSession) -> Response:
    async with sand_session_factory() as sand_session:
        auth = await _auth_device(request, db_session, sand_session)
        if auth is None:
            return Response(content=b"", media_type="image/jpeg", status_code=401)
        row = (await sand_session.execute(text(
            "SELECT path FROM rks_mobile_photos WHERE id = :id"), {"id": photo_id})).mappings().first()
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


mobile_router = Router("/api", route_handlers=[
    api_rks_enroll_code, api_m_enroll, api_m_logout, api_m_sync, api_m_reports, api_m_photos,
    api_m_task_report, api_m_task_photos, api_m_photo,
    api_m_return, api_mytrago_workers, api_rks_devices, api_rks_unbind,
])