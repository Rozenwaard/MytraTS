"""Новые заявки РКС: пакетная загрузка ФЛ/ЮЛ, разбор и импорт в rks_task.

Формат ФЛ: 6 колонок (ФИО, лицевой счёт, ПУ, адрес, телефон, задание).
Формат ЮЛ: 10 колонок (№, вид услуги, договор, адрес, организация, контакты,
точка присоединения, тип ПУ, № ПУ, примечания). В шапке ЮЛ две строки, третья
строка в файле РКС бывает служебной — её пропускаем.

Пакет загрузки = один файл = одна заявка. Ручные поля: № заявки и исх. письмо.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
from datetime import date, datetime
from typing import Any

from python_calamine import CalamineWorkbook
from sqlalchemy import text

from services.inbound import _default_due_date, _upload_norm_addr
from services.rks import STATUS_DONE, STATUS_SENT, _cell_to_str, _clean
from services.rks_grids import resolve_grid, resolve_settlement

FL_FORMAT = "ФЛ"
UL_FORMAT = "ЮЛ"
WORK_TYPES = ("Проверка", "Инструментальная проверка")
COMPLETED_STATUSES = (STATUS_DONE, STATUS_SENT)
DEFAULT_CUSTOMER = "РКС"
FL_REPEAT_WINDOW_DAYS = 30

RKS_OBJECT_TYPE = "ИЖС"


def _canon_model(value: Any) -> str:
    return re.sub(r"[^0-9a-zа-яё]+", "", (str(value or "")).lower())


def _phase_key(value: Any) -> str | None:
    text = str(value or "").strip().lower()
    if text in {"3", "3ф", "3.0", "3,0", "3,00"}:
        return "3ф"
    if text in {"1", "1ф", "1.0", "1,0", "1,00"}:
        return "1ф"
    return None


def _phase_index(rows: list[Any]) -> tuple[dict[str, str], list[str]]:
    counts: dict[str, dict[str, int]] = {}
    for row in rows:
        key = _canon_model(row["meter_model"])
        phase = _phase_key(row["phase"])
        if key and phase:
            counts.setdefault(key, {}).setdefault(phase, 0)
            counts[key][phase] += 1
    phase_by_model = {
        key: max(phases, key=phases.get)
        for key, phases in counts.items()
    }
    return phase_by_model, sorted(phase_by_model, key=len, reverse=True)


def _resolve_phase(model: str | None, fl_yul: str,
                   phase_by_model: dict[str, str], phase_keys: list[str]) -> str | None:
    if not model:
        return None
    key = _canon_model(model)
    if key in phase_by_model:
        return phase_by_model[key]
    for candidate in phase_keys:
        if len(candidate) >= 4 and (key.startswith(candidate) or candidate.startswith(key)):
            return phase_by_model[candidate]
    low = model.lower()
    if "3*" in low or "3х" in low or "3x" in low or "3×" in low or "380" in low:
        return "3ф"
    return "3ф" if fl_yul == UL_FORMAT else "1ф"


async def ensure_rks_upload_schema(sand_session) -> None:
    """Создаёт пакет загрузки и добавляет поля задания (идемпотентно)."""
    await sand_session.execute(text(
        "CREATE TABLE IF NOT EXISTS rks_upload ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "created_at TEXT, created_by INTEGER, "
        "source_format TEXT, source_filename TEXT, source_sha256 TEXT, "
        "request_number TEXT, letter_number TEXT, work_type TEXT, "
        "rows_total INTEGER DEFAULT 0, rows_imported INTEGER DEFAULT 0, "
        "rows_skipped INTEGER DEFAULT 0, errors_json TEXT)"
    ))
    upload_cols = {r[1] for r in (await sand_session.execute(text(
        "PRAGMA table_info('rks_upload')"))).all()}
    for col in ("customer", "grid"):
        if upload_cols and col not in upload_cols:
            await sand_session.execute(text(f"ALTER TABLE rks_upload ADD COLUMN {col} TEXT"))
    task_cols = {r[1] for r in (await sand_session.execute(text(
        "PRAGMA table_info('rks_task')"))).all()}
    if "upload_id" not in task_cols:
        await sand_session.execute(text("ALTER TABLE rks_task ADD COLUMN upload_id INTEGER"))
    if "task_text" not in task_cols:
        await sand_session.execute(text("ALTER TABLE rks_task ADD COLUMN task_text TEXT"))
    for col in ("customer", "grid", "tag", "planned_at", "report", "duplicate_of"):
        if task_cols and col not in task_cols:
            await sand_session.execute(text(f"ALTER TABLE rks_task ADD COLUMN {col} TEXT"))
    point_cols = {r[1] for r in (await sand_session.execute(text(
        "PRAGMA table_info('rks_consumer_point')"))).all()}
    for col in ("object_type", "apartment", "transformation_coefficient"):
        if point_cols and col not in point_cols:
            await sand_session.execute(text(f"ALTER TABLE rks_consumer_point ADD COLUMN {col} TEXT"))
    report_cols = {r[1] for r in (await sand_session.execute(text(
        "PRAGMA table_info('rks_mobile_reports')"))).all()}
    if report_cols and "mpi" not in report_cols:
        await sand_session.execute(text("ALTER TABLE rks_mobile_reports ADD COLUMN mpi TEXT"))
    await sand_session.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_rks_task_upload_id ON rks_task(upload_id)"))
    await sand_session.execute(text(
        "CREATE TABLE IF NOT EXISTS rks_duty_executors ("
        "assignee TEXT PRIMARY KEY, sort_order INTEGER DEFAULT 0, updated_at TEXT)"))
    await sand_session.commit()


def _norm_header(value: Any) -> str:
    s = _clean(value) or ""
    return " ".join(s.lower().split())


_ADDRESS_TYPE_WORDS = frozenset(
    "г город гор ул улица д дом кв квартира корп корпус стр строение пом помещение "
    "оф офис № пр проспект пр-кт пр-д проезд пер переулок ш шоссе наб набережная "
    "б-р бульвар пл площадь аллея линия мкр микрорайон тер территория пос поселок "
    "посёлок дер деревня с село ст станица пгт гп кп снт кв-л квартал массив "
    "остров уч х хутор".split()
)


def _pu_key(serial: Any, model: Any) -> str:
    """Идентификатор ПУ в рамках одной точки: серийник, при его отсутствии — модель."""
    serial_text = re.sub(r"\s+", "", str(serial or "").strip().lower())
    if serial_text:
        return serial_text
    return re.sub(r"[^0-9a-zа-яё]+", "", str(model or "").strip().lower())


def _address_key(value: Any) -> str:
    """Ключ адреса для поиска активного дубля.

    Форматы загрузок различаются: «Всеволожск, Верхняя, д.11» и
    «Всеволожск г, Верхняя ул, Дом № 11» должны давать один ключ.
    """
    s = _upload_norm_addr(value).lower().replace("ё", "е")
    s = re.sub(r"[^0-9a-zа-я]+", " ", s)
    return " ".join(part for part in s.split() if part not in _ADDRESS_TYPE_WORDS)


def _tag_list(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(tag).strip() for tag in raw if str(tag).strip()]
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(tag).strip() for tag in parsed if str(tag).strip()]
        return [str(parsed).strip()] if str(parsed).strip() else []
    except Exception:
        return [tag.strip() for tag in str(raw).split(",") if tag.strip()]


def _merge_tags(raw: Any, extra: list[str]) -> str | None:
    tags: list[str] = []
    for tag in _tag_list(raw) + list(extra or []):
        if tag and tag not in tags:
            tags.append(tag)
    return json.dumps(tags, ensure_ascii=False) if tags else None


def _auto_tags(*texts: Any) -> list[str]:
    """Автотэги ФЛ по тексту колонки «Задание»."""
    text = " ".join(str(value or "") for value in texts).replace("ё", "е").lower()
    tags: list[str] = []
    if re.search(r"(?<![0-9a-zа-я])мпи(?![0-9a-zа-я])", text):
        tags.append("МПИ")
    if re.search(r"нет\s+дистанционной\s+передачи\s+показаний", text):
        tags.append("Неопрос")
    return tags


def _header_index(header: list[Any], name: str) -> int | None:
    target = _norm_header(name)
    for i, value in enumerate(header):
        if _norm_header(value) == target:
            return i
    return None


def _require_headers(header: list[Any], names: tuple[str, ...], label: str) -> dict[str, int]:
    indexes: dict[str, int] = {}
    missing: list[str] = []
    for name in names:
        idx = _header_index(header, name)
        if idx is None:
            missing.append(name)
        else:
            indexes[name] = idx
    if missing:
        raise ValueError(f"Формат {label}: не найдены колонки: {', '.join(missing)}")
    return indexes


def _row_value(row: list[Any], idx: int) -> Any:
    return row[idx] if idx < len(row) else None


def split_meter(raw: Any) -> tuple[str | None, str | None]:
    """Разбирает ФЛ-ПУ вида «Модель//серийный», «Модель / серийный» или «..., номер ...»."""
    s = _clean(raw)
    if not s or s.lower() in {"нет", "б/н", "бн", "-", "—"}:
        return None, None

    m = re.match(r"^(.*?),\s*номер\s+(.+)$", s, re.I)
    if m:
        model, serial = m.group(1), m.group(2)
    elif "//" in s:
        model, serial = s.split("//", 1)
    elif "/" in s:
        model, serial = s.rsplit("/", 1)
    else:
        model, serial = s, ""

    model = model.strip().strip("/").strip()
    serial = serial.strip().strip("/").strip()
    if model.lower() in {"нет", "б/н", "бн", "-", "—"}:
        model = ""
    if serial.lower() in {"нет", "б/н", "бн", "-", "—"}:
        serial = ""
    return model or None, serial or None


def _find_header(rows: list[list[Any]]) -> int:
    for i, row in enumerate(rows):
        if any(_norm_header(v) for v in row):
            return i
    return 0


def parse_rks_upload(content: bytes, fl_yul: str, work_type: str | None = None) -> dict[str, Any]:
    """Разбирает новый файл РКС. Возвращает строки, ошибки и число кандидатов."""
    try:
        wb = CalamineWorkbook.from_filelike(io.BytesIO(content))
        rows = [list(r) for r in wb.get_sheet_by_index(0).to_python()]
    except Exception as exc:
        raise ValueError("Не удалось прочитать Excel-файл") from exc

    if not rows:
        raise ValueError("В файле нет строк")
    header_idx = _find_header(rows)
    header = rows[header_idx]
    header_norm = {_norm_header(v) for v in header if _norm_header(v)}

    is_fl = "прибор учета" in header_norm and "задание" in header_norm and "лицевой счет" in header_norm
    is_ul = "вид услуги" in header_norm and "№ договора" in header_norm and "адрес объекта" in header_norm
    is_route = any("дата посещения" in h for h in header_norm)

    if is_route:
        raise ValueError("Маршрутный лист пока не загружается: это второй этап")
    if fl_yul == FL_FORMAT and not is_fl:
        raise ValueError("Выбран переключатель ФЛ, но файл не похож на заявки ФЛ")
    if fl_yul == UL_FORMAT and not is_ul:
        raise ValueError("Выбран переключатель ЮЛ, но файл не похож на заявки ЮЛ")
    if fl_yul not in (FL_FORMAT, UL_FORMAT):
        raise ValueError("Укажите формат: ФЛ или ЮЛ")

    if work_type not in WORK_TYPES:
        raise ValueError("Выберите вид работ: Проверка или Инструментальная проверка")

    if fl_yul == FL_FORMAT:
        cols = _require_headers(header, (
            "Наименование потребителя", "Лицевой счет", "Прибор учета",
            "Адрес энергоснабжаемого объекта", "Телефон", "Задание",
        ), "ФЛ")
        out: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        total = 0
        for source_row, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
            if not any(v not in (None, "") for v in row):
                continue
            name = _clean(_row_value(row, cols["Наименование потребителя"]))
            contract = _cell_to_str(_row_value(row, cols["Лицевой счет"]))
            address = _clean(_row_value(row, cols["Адрес энергоснабжаемого объекта"]))
            phone = _cell_to_str(_row_value(row, cols["Телефон"]))
            task_text = _clean(_row_value(row, cols["Задание"]))
            meter_model, meter_serial = split_meter(_row_value(row, cols["Прибор учета"]))
            if not name and not contract and not address and not task_text:
                continue
            total += 1
            if not name or not contract or not address:
                errors.append({"row": source_row, "error": "Не заполнены ФИО, лицевой счёт или адрес"})
                continue
            object_type, apartment = RKS_OBJECT_TYPE, None
            grid, admin_rayon = resolve_grid(address)
            out.append({
                "source_row": source_row, "consumer_name": name, "contract_number": contract,
                "address": address, "phone": phone, "meter_model": meter_model,
                "meter_serial": meter_serial, "task_text": task_text,
                "work_type": work_type, "work_type_raw": task_text,
                "object_type": object_type, "apartment": apartment,
                "grid": grid, "admin_district": resolve_settlement(address),
                "admin_rayon": admin_rayon,
            })
        return {"rows": out, "errors": errors, "total": total, "format": FL_FORMAT}

    cols = _require_headers(header, (
        "Вид услуги", "№ Договора", "Адрес объекта", "Наименование организации/",
        "Номер телефона/ Email", "Тип прибора учета/ТТ/Трансформаторов напряжения/АВ",
        "№  ПУ",
    ), "ЮЛ")
    out = []
    errors = []
    total = 0
    for source_row, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        if not any(v not in (None, "") for v in row):
            continue
        service_raw = _cell_to_str(_row_value(row, cols["Вид услуги"]))
        if not service_raw:
            continue
        # Служебная строка-заглушка в образце РКС (1,2,3,...) не является заявкой.
        if service_raw.strip().replace(".", "", 1).isdigit():
            continue
        service = _clean(service_raw) or ""
        work = work_type
        name = _clean(_row_value(row, cols["Наименование организации/"]))
        contract = _cell_to_str(_row_value(row, cols["№ Договора"]))
        address = _clean(_row_value(row, cols["Адрес объекта"]))
        phone = _cell_to_str(_row_value(row, cols["Номер телефона/ Email"]))
        meter_model = _clean(_row_value(row, cols["Тип прибора учета/ТТ/Трансформаторов напряжения/АВ"]))
        meter_serial = _cell_to_str(_row_value(row, cols["№  ПУ"]))
        if not name or not contract or not address:
            total += 1
            errors.append({"row": source_row, "error": "Не заполнены организация, договор или адрес"})
            continue
        total += 1
        object_type, apartment = RKS_OBJECT_TYPE, None
        grid, admin_rayon = resolve_grid(address)
        out.append({
            "source_row": source_row, "consumer_name": name, "contract_number": contract,
            "address": address, "phone": phone, "meter_model": meter_model,
            "meter_serial": meter_serial, "task_text": None,
            "work_type": work, "work_type_raw": service,
            "object_type": object_type, "apartment": apartment,
            "grid": grid, "admin_district": resolve_settlement(address),
            "admin_rayon": admin_rayon,
        })
    return {"rows": out, "errors": errors, "total": total, "format": UL_FORMAT}


async def import_rks_upload(
    sand_session,
    *,
    user_id: int,
    fl_yul: str,
    filename: str,
    content: bytes,
    request_number: str,
    letter_number: str,
    work_type: str | None,
    parsed: dict[str, Any],
    now: datetime,
) -> dict[str, Any]:
    await ensure_rks_upload_schema(sand_session)
    created_at = now.strftime("%Y-%m-%d %H:%M:%S")
    year_suffix = now.strftime("%y")
    sha = hashlib.sha256(content).hexdigest()
    due_date = _default_due_date(fl_yul, now.date())

    existing = (await sand_session.execute(text(
        "SELECT task_number FROM rks_task WHERE task_number LIKE :p"), {"p": f"%-{year_suffix}"}
    )).fetchall()
    seq = max((int(n[0].split("-")[0]) for n in existing
               if n[0] and "-" in n[0] and n[0].split("-")[0].isdigit()), default=0)

    upload_result = await sand_session.execute(text(
        "INSERT INTO rks_upload (created_at, created_by, source_format, source_filename, "
        "source_sha256, request_number, letter_number, work_type, customer, grid, rows_total, rows_imported, "
        "rows_skipped, errors_json) VALUES (:created_at, :created_by, :source_format, "
        ":source_filename, :source_sha256, :request_number, :letter_number, :work_type, :customer, :grid, "
        ":rows_total, 0, 0, :errors_json)"),
        {"created_at": created_at, "created_by": user_id, "source_format": fl_yul,
         "source_filename": filename, "source_sha256": sha,
         "request_number": request_number, "letter_number": letter_number,
         "work_type": work_type, "customer": DEFAULT_CUSTOMER, "grid": None,
         "rows_total": parsed.get("total", 0),
         "errors_json": json.dumps(parsed.get("errors", []), ensure_ascii=False)})
    upload_id = upload_result.lastrowid

    try:
        phase_rows = (await sand_session.execute(text(
            "SELECT meter_model, phase FROM meter_model_phase"))).mappings().all()
        phase_by_model, phase_keys = _phase_index(phase_rows)
    except Exception:
        phase_by_model, phase_keys = {}, []

    consumer_cache: dict[str, int] = {}
    point_cache: dict[tuple[int, str, str], int] = {}
    errors = list(parsed.get("errors", []))
    imported = 0
    skipped = len(errors)

    for raw in parsed.get("rows", []):
        contract = raw["contract_number"]
        consumer_key = contract
        consumer_id = consumer_cache.get(consumer_key)
        if consumer_id is None:
            existing_consumer = (await sand_session.execute(text(
                "SELECT id, consumer_name FROM rks_consumer WHERE contract_number = :c ORDER BY id LIMIT 1"),
                {"c": contract})).mappings().first()
            if existing_consumer is None:
                result = await sand_session.execute(text(
                    "INSERT INTO rks_consumer (contract_number, energy_object_code, fl_yul, "
                    "department, consumer_name, phone, created_at, updated_at, source_file, source_row) "
                    "VALUES (:contract_number, :energy_object_code, :fl_yul, NULL, :consumer_name, "
                    ":phone, :created_at, :created_at, :source_file, :source_row)"),
                    {"contract_number": contract, "energy_object_code": contract, "fl_yul": fl_yul,
                     "consumer_name": raw["consumer_name"], "phone": raw["phone"],
                     "created_at": created_at, "source_file": filename, "source_row": raw["source_row"]})
                consumer_id = result.lastrowid
            else:
                consumer_id = existing_consumer["id"]
                # Старые тестовые карточки с тем же договором не должны перекрывать реальные имена.
                if (existing_consumer["consumer_name"] or "").strip().lower().startswith("тест"):
                    await sand_session.execute(text(
                        "UPDATE rks_consumer SET consumer_name = :name, phone = COALESCE(:phone, phone), "
                        "fl_yul = :fl_yul, updated_at = :updated_at WHERE id = :id"),
                        {"name": raw["consumer_name"], "phone": raw["phone"] or None, "fl_yul": fl_yul,
                         "updated_at": created_at, "id": consumer_id})
                else:
                    # Телефон — актуальный реквизит регистрации; обновляем его и у существующей карточки.
                    await sand_session.execute(text(
                        "UPDATE rks_consumer SET phone = COALESCE(:phone, phone), updated_at = :updated_at "
                        "WHERE id = :id"),
                        {"phone": raw["phone"] or None, "updated_at": created_at, "id": consumer_id})
            consumer_cache[consumer_key] = consumer_id

        # Активный дубль: договор + нормализованный адрес + вид работ + ПУ.
        # Один договор/адрес может содержать несколько ПУ — их нельзя схлопывать.
        active_rows = (await sand_session.execute(text(
            "SELECT t.id, t.task_number, t.point_id, t.status, t.upload_id, t.tag, p.address, "
            "p.meter_serial, p.meter_model "
            "FROM rks_task t JOIN rks_consumer_point p ON p.id = t.point_id "
            "WHERE p.consumer_id = :cid AND COALESCE(t.work_type, '') = :wt "
            "AND t.status NOT IN (:done, :sent) "
            "ORDER BY CASE t.status WHEN 'В работе' THEN 0 WHEN 'Доставлено на МП' THEN 1 "
            "WHEN 'Назначено' THEN 2 ELSE 3 END, t.id"),
            {"cid": consumer_id, "wt": raw["work_type"], "done": STATUS_DONE, "sent": STATUS_SENT}
        )).mappings().all()
        auto_tags = _auto_tags(raw.get("task_text"), raw.get("work_type_raw"))
        raw_pu_key = _pu_key(raw.get("meter_serial"), raw.get("meter_model"))
        target = next(
            (
                row for row in active_rows
                if _address_key(row["address"]) == _address_key(raw["address"])
                and _pu_key(row["meter_serial"], row["meter_model"]) == raw_pu_key
            ),
            None,
        )
        # Для ФЛ надёжный маркер — номер ЭО (лицевой счёт). Если активное
        # задание по нему уже есть, обновляем его, даже если адрес/ПУ в новой
        # заявке поменялись; новый ПУ при этом перезаписывается в точке.
        if target is None and fl_yul == FL_FORMAT and active_rows:
            target = next(
                (row for row in active_rows
                 if _address_key(row["address"]) == _address_key(raw["address"])),
                active_rows[0],
            )

        if target is None and fl_yul == FL_FORMAT:
            # Повторную ФЛ-заявку не создаём, если по этому ЭО работа уже
            # выполнена/отправлена менее 30 календарных дней назад.
            recent = (await sand_session.execute(text(
                "SELECT t.task_number, t.status, "
                "COALESCE(r.done_day, t.work_date, substr(r.submitted_at, 1, 10)) AS work_day "
                "FROM rks_task t JOIN rks_consumer_point p ON p.id = t.point_id "
                "LEFT JOIN rks_mobile_reports r ON r.rowid = ("
                "SELECT r2.rowid FROM rks_mobile_reports r2 "
                "WHERE r2.task_number = t.task_number "
                "ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1) "
                "WHERE p.consumer_id = :cid AND COALESCE(t.work_type, '') = :wt "
                "AND t.status IN (:done, :sent) "
                "ORDER BY work_day DESC, t.id DESC LIMIT 1"),
                {"cid": consumer_id, "wt": raw["work_type"],
                 "done": STATUS_DONE, "sent": STATUS_SENT})).mappings().first()
            work_day = None
            if recent and recent["work_day"]:
                try:
                    work_day = date.fromisoformat(str(recent["work_day"])[:10])
                except ValueError:
                    work_day = None
            if work_day is not None and 0 <= (now.date() - work_day).days < FL_REPEAT_WINDOW_DAYS:
                errors.append({
                    "row": raw["source_row"],
                    "error": (
                        f"Смотрите выполнение за {work_day:%d.%m.%Y}, ЭО {contract}: "
                        f"задание {recent['task_number']} — {recent['status']}. "
                        "Повторно не создаётся."
                    ),
                })
                skipped += 1
                continue

        if target is not None:
            point_id = target["point_id"]
            await sand_session.execute(text(
                "UPDATE rks_consumer_point SET address = COALESCE(:address, address), "
                "meter_serial = COALESCE(:meter_serial, meter_serial), "
                "meter_model = COALESCE(:meter_model, meter_model), "
                "phase = COALESCE(:phase, phase), object_type = :object_type, apartment = NULL, "
                "admin_district = COALESCE(:admin_district, admin_district), "
                "admin_rayon = COALESCE(:admin_rayon, admin_rayon) WHERE id = :id"),
                {"address": raw["address"] or None, "meter_serial": raw["meter_serial"] or None,
                 "meter_model": raw["meter_model"] or None,
                 "phase": _resolve_phase(raw["meter_model"], fl_yul, phase_by_model, phase_keys),
                 "object_type": RKS_OBJECT_TYPE, "admin_district": raw.get("admin_district"),
                 "admin_rayon": raw.get("admin_rayon"), "id": point_id})
            old_upload_id = target["upload_id"]
            await sand_session.execute(text(
                "UPDATE rks_task SET upload_id = :upload_id, letter_number = :letter_number, "
                "customer = :customer, task_text = :task_text, work_type_raw = :work_type_raw, "
                "task_type = :task_type, source_file = :source_file, source_row = :source_row, "
                "tag = :tag WHERE id = :id"),
                {"upload_id": upload_id, "letter_number": letter_number,
                 "customer": DEFAULT_CUSTOMER, "task_text": raw["task_text"],
                 "work_type_raw": raw["work_type_raw"], "task_type": "Внеплановый",
                 "source_file": filename, "source_row": raw["source_row"],
                 "tag": _merge_tags(target.get("tag"), auto_tags), "id": target["id"]})
            if old_upload_id and old_upload_id != upload_id:
                await sand_session.execute(text(
                    "DELETE FROM rks_upload WHERE id = :old AND "
                    "NOT EXISTS (SELECT 1 FROM rks_task WHERE upload_id = :old)"),
                    {"old": old_upload_id})
            imported += 1
            continue

        pkey = (consumer_id, raw["address"] or "", raw["meter_serial"] or "")
        point_phase = _resolve_phase(raw["meter_model"], fl_yul, phase_by_model, phase_keys)
        point_object, point_apartment = RKS_OBJECT_TYPE, None
        point_id = point_cache.get(pkey)
        if point_id is None:
            point_id = (await sand_session.execute(text(
                "SELECT id FROM rks_consumer_point WHERE consumer_id = :cid AND address IS :addr "
                "AND meter_serial IS :meter ORDER BY id LIMIT 1"),
                {"cid": consumer_id, "addr": raw["address"], "meter": raw["meter_serial"]})).scalar()
            if point_id is None:
                result = await sand_session.execute(text(
                    "INSERT INTO rks_consumer_point (consumer_id, address, meter_serial, meter_model, phase, "
                    "object_type, apartment, admin_district, admin_rayon, created_at, source_file, source_row) "
                    "VALUES (:consumer_id, :address, :meter_serial, :meter_model, :phase, "
                    ":object_type, :apartment, :admin_district, :admin_rayon, :created_at, :source_file, :source_row)"),
                    {"consumer_id": consumer_id, "address": raw["address"], "meter_serial": raw["meter_serial"],
                     "meter_model": raw["meter_model"], "phase": point_phase,
                     "object_type": point_object, "apartment": point_apartment,
                     "admin_district": raw.get("admin_district"), "admin_rayon": raw.get("admin_rayon"),
                     "created_at": created_at, "source_file": filename, "source_row": raw["source_row"]})
                point_id = result.lastrowid
            else:
                await sand_session.execute(text(
                    "UPDATE rks_consumer_point SET meter_model = COALESCE(meter_model, :mm), "
                    "phase = COALESCE(phase, :phase), object_type = COALESCE(object_type, :object_type), "
                    "apartment = COALESCE(apartment, :apartment), "
                    "admin_district = COALESCE(admin_district, :admin_district), "
                    "admin_rayon = COALESCE(admin_rayon, :admin_rayon) WHERE id = :id"),
                    {"mm": raw["meter_model"], "phase": point_phase, "object_type": point_object,
                     "apartment": point_apartment, "admin_district": raw.get("admin_district"),
                     "admin_rayon": raw.get("admin_rayon"), "id": point_id})
            point_cache[pkey] = point_id

        seq += 1
        await sand_session.execute(text(
            "INSERT INTO rks_task (point_id, task_number, month, work_type, work_type_raw, note, "
            "letter_number, work_date, match_source, status, task_type, due_date, customer, grid, "
            "created_at, source_file, source_row, upload_id, task_text, tag) "
            "VALUES (:point_id, :task_number, NULL, :work_type, :work_type_raw, NULL, :letter_number, NULL, "
            "NULL, :status, :task_type, :due_date, :customer, :grid, :created_at, "
            ":source_file, :source_row, :upload_id, :task_text, :tag)"),
            {"point_id": point_id, "task_number": f"{seq}-{year_suffix}",
             "work_type": raw["work_type"], "work_type_raw": raw["work_type_raw"],
             "letter_number": letter_number, "status": "Создано", "task_type": "Внеплановый",
             "due_date": due_date, "customer": DEFAULT_CUSTOMER, "grid": raw.get("grid"),
             "created_at": created_at, "source_file": filename, "source_row": raw["source_row"],
             "upload_id": upload_id, "task_text": raw["task_text"],
             "tag": _merge_tags(None, auto_tags)})
        imported += 1

    await sand_session.execute(text(
        "UPDATE rks_upload SET rows_imported = :imported, rows_skipped = :skipped, "
        "errors_json = :errors WHERE id = :id"),
        {"imported": imported, "skipped": skipped, "errors": json.dumps(errors, ensure_ascii=False),
         "id": upload_id})
    return {"upload_id": upload_id, "rows_imported": imported, "rows_skipped": skipped, "errors": errors}


async def cancel_rks_upload(sand_session, upload_id: int) -> dict:
    """Удаляет задания загрузки, кроме выполненных и отправленных.

    Вызывающий код отвечает за commit и удаление файлов из photo_paths.
    """
    upload = (await sand_session.execute(
        text("SELECT id, source_filename, customer, created_by FROM rks_upload WHERE id = :id"),
        {"id": upload_id},
    )).mappings().first()
    if upload is None:
        raise LookupError("Загрузка не найдена")

    tasks = (await sand_session.execute(text(
        "SELECT id, task_number, point_id, status FROM rks_task WHERE upload_id = :id"),
        {"id": upload_id})).mappings().all()
    deletable = [r for r in tasks if (r["status"] or "") not in COMPLETED_STATUSES]
    kept = [r for r in tasks if (r["status"] or "") in COMPLETED_STATUSES]
    if not deletable:
        raise ValueError("Нет заданий для отмены: все выполнены или отправлены")

    task_numbers = [r["task_number"] for r in deletable if r["task_number"]]
    point_ids = sorted({r["point_id"] for r in deletable if r["point_id"] is not None})
    photo_paths: list[str] = []
    reports_deleted = 0
    photos_deleted = 0

    if task_numbers:
        names = ", ".join(f":tn{i}" for i in range(len(task_numbers)))
        params = {f"tn{i}": tn for i, tn in enumerate(task_numbers)}
        photo_rows = (await sand_session.execute(text(
            f"SELECT path FROM rks_mobile_photos WHERE task_number IN ({names})"), params)).mappings().all()
        photo_paths = [r["path"] for r in photo_rows if r["path"]]
        photos_deleted = len(photo_rows)
        await sand_session.execute(text(
            f"DELETE FROM rks_mobile_photos WHERE task_number IN ({names})"), params)
        reports_deleted = (await sand_session.execute(text(
            f"DELETE FROM rks_mobile_reports WHERE task_number IN ({names})"), params)).rowcount or 0
        await sand_session.execute(text(
            f"DELETE FROM rks_task_assignees WHERE task_number IN ({names})"), params)
        await sand_session.execute(text(
            f"DELETE FROM rks_task WHERE task_number IN ({names})"), params)

    consumer_ids: list[int] = []
    if point_ids:
        pnames = ", ".join(f":pid{i}" for i in range(len(point_ids)))
        pparams = {f"pid{i}": pid for i, pid in enumerate(point_ids)}
        consumer_ids = sorted({
            r[0] for r in (await sand_session.execute(text(
                f"SELECT DISTINCT consumer_id FROM rks_consumer_point WHERE id IN ({pnames})"), pparams)).all()
            if r[0] is not None
        })
        await sand_session.execute(text(
            f"DELETE FROM rks_consumer_point WHERE id IN ({pnames}) AND NOT EXISTS "
            "(SELECT 1 FROM rks_task t WHERE t.point_id = rks_consumer_point.id)"), pparams)

    if consumer_ids:
        cnames = ", ".join(f":cid{i}" for i in range(len(consumer_ids)))
        cparams = {f"cid{i}": cid for i, cid in enumerate(consumer_ids)}
        await sand_session.execute(text(
            f"DELETE FROM rks_consumer WHERE id IN ({cnames}) AND NOT EXISTS "
            "(SELECT 1 FROM rks_consumer_point p WHERE p.consumer_id = rks_consumer.id)"), cparams)

    remaining = (await sand_session.execute(text(
        "SELECT COUNT(*) FROM rks_task WHERE upload_id = :id"), {"id": upload_id})).scalar() or 0
    upload_deleted = False
    if remaining == 0:
        await sand_session.execute(text("DELETE FROM rks_upload WHERE id = :id"), {"id": upload_id})
        upload_deleted = True

    return {
        "success": True,
        "upload_id": upload_id,
        "deleted_tasks": len(deletable),
        "kept_tasks": len(kept),
        "reports_deleted": reports_deleted,
        "photos_deleted": photos_deleted,
        "upload_deleted": upload_deleted,
        "photo_paths": photo_paths,
    }
