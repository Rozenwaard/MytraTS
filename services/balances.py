"""Балансы: импорт выгрузки «cf_doned_work» и реестры."""
from __future__ import annotations

import io
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import text

from services.address import region_from

TABLE = "mobnuis"
_MOBNUIS_COLUMNS = (
    ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
    ("source_row", "INTEGER"),
    ("source_department", "TEXT"),
    ("district", "TEXT"),
    ("route_number", "TEXT"),
    ("executor", "TEXT"),
    ("co_executors", "TEXT"),
    ("act_type", "TEXT"),
    ("act_date", "TEXT"),
    ("planned_date", "TEXT"),
    ("fl_yul", "TEXT"),
    ("address", "TEXT"),
    ("eo_number", "TEXT"),
    ("tu_code", "TEXT"),
    ("meter_number", "TEXT"),
    ("phase", "TEXT"),
    ("work_type", "TEXT"),
    ("region", "TEXT"),
    ("grid", "TEXT"),
    ("task_report", "TEXT"),
    ("norm", "INTEGER"),
    ("department", "TEXT"),
    ("locale", "TEXT"),
    ("report", "TEXT"),
    ("status", "TEXT"),
    ("reestr_number", "TEXT"),
    ("reestr_date", "TEXT"),
    ("loaded_at", "TEXT"),
    ("duplicate_of", "TEXT"),
)


def _mobnuis_create_sql(table: str = TABLE) -> str:
    columns = ", ".join(f"{name} {kind}" for name, kind in _MOBNUIS_COLUMNS)
    return f"CREATE TABLE {table} ({columns})"

# Файловое «Отделение» → код сети (для поля «Филиал»).
BRANCH_BY_DEPARTMENT = {
    "Кингисеппские ЭС": "КнЭС",
    "Выборгские ЭС": "ВЭС",
    "Кабельная сеть": "КС",
    "Тихвинские ЭС": "ТхЭС",
    "Новоладожские ЭС": "НлЭС",
    "Северные ЭС": "СЭС",
    "Гатчинские ЭС": "ГтЭС",
    "Южные ЭС": "ЮЭС",
    "Санкт-Петербургские высоковольтные электрические сети": "СПбВЭС",
}

# Вид работ из файла → вид работ в отчёте (work_catalog, заказчик РЛЭ).
WORK_REPORT_MAP = {
    "Снятие показаний": "Массовое КСП",
    "Проведение инструментальных проверок": "Инструментальная проверка",
    "Допуск в эксплуатацию ПУ": "Допуск ПУ",
    "Восстановление опроса ИИК": "Восстановление опроса",
}
PHASE_WORKS = {"Проведение инструментальных проверок", "Допуск в эксплуатацию ПУ"}
# Соисполнитель обязателен только для этих видов работ (3ф).
COEXECUTOR_REQUIRED_WORKS = {"Инструментальная проверка 3ф", "Допуск ПУ 3ф"}
ALCOR_TITLE = "Выполнение задания в Алькоре"
ALCOR_KEY = "__alcor__"
# Фолбэк региона по отделению исполнителя (когда адрес не распознан).
REGION_BY_DEPARTMENT = {
    "Выборгское отделение": "ЛО",
    "Приозерское отделение": "ЛО",
    "Кингисеппское отделение": "ЛО",
    "Гатчинское отделение": "ЛО",
    "Тихвинское отделение": "ЛО",
    "Новоладожское отделение": "ЛО",
}

# Приоритет при мердже дублей: успешный акт важнее недопуска.
ACT_PRIORITY = {
    "Акт снятия контрольного показания": 3,
    "Акт инструментальной проверки": 2,
    "Акт допуска в эксплуатацию прибора учета": 1,
    "Акт недопуска": 0,
}

FIELD_HEADERS = {
    "source_department": "Отделение",
    "district": "Участок",
    "route_number": "№ маршрута",
    "executor": "Исполнитель",
    "co_executors": "Соисполнители",
    "act_type": "Тип акта",
    "act_date": "Дата акта",
    "planned_date": "Плановая дата выполнения задания",
    "fl_yul": "Субъект (физическое /юридическое лицо)",
    "address": "Адрес ТУ",
    "contract": "№ Договора энергоснабжения",
    "eo_code": "Код энергообъекта",
    "tu_code": "Код ТУ",
    "meter_number": "Номер ПУ",
    "phase": "ПУ однофазный/трехфазный",
    "work_type": "Вид работ",
}


def _norm_header(value: Any) -> str:
    return " ".join(str(value or "").replace("\n", " ").split()).strip().lower()


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _date_iso(value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raw = str(value).strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y", "%Y.%m.%d"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def _norm_person(value: Any) -> str:
    raw = str(value or "").strip()
    raw = re.sub(r"\([^)]*\)", " ", raw)
    raw = raw.lower().replace("ё", "е")
    raw = re.sub(r"[^0-9a-zа-я]+", " ", raw)
    return " ".join(raw.split())


def _user_index(users: list[dict]) -> tuple[dict, dict, dict]:
    exact: dict[str, dict] = {}
    by_surname_first: dict[tuple[str, str], list[dict]] = defaultdict(list)
    by_initials: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for user in users:
        names = [user.get("full_name"), user.get("executor_name")]
        for raw in names:
            norm = _norm_person(raw)
            if not norm:
                continue
            exact.setdefault(norm, user)
            tokens = norm.split()
            if len(tokens) >= 2:
                by_surname_first[(tokens[0], tokens[1])].append(user)
            if len(tokens) >= 3:
                by_initials[(tokens[0], tokens[1][:1], tokens[2][:1])].append(user)

    def dedupe(index):
        result = {}
        for key, values in index.items():
            uniq = []
            seen = set()
            for item in values:
                ident = item.get("id")
                if ident not in seen:
                    seen.add(ident)
                    uniq.append(item)
            result[key] = uniq
        return result

    return exact, dedupe(by_surname_first), dedupe(by_initials)


def _match_user(raw: str, exact: dict, by_sf: dict, by_initials: dict) -> dict | None:
    norm = _norm_person(raw)
    if not norm:
        return None
    if norm in exact:
        return exact[norm]
    tokens = norm.split()
    if len(tokens) >= 2:
        candidates = by_sf.get((tokens[0], tokens[1]), [])
        if len(candidates) == 1:
            return candidates[0]
    if len(tokens) >= 3 and (len(tokens[1]) <= 1 or len(tokens[2]) <= 1):
        candidates = by_initials.get((tokens[0], tokens[1][:1], tokens[2][:1]), [])
        if len(candidates) == 1:
            return candidates[0]
    return None


def _parse_work_report(work_type: str, phase: str) -> str | None:
    if work_type not in WORK_REPORT_MAP:
        return None
    base = WORK_REPORT_MAP[work_type]
    if work_type in PHASE_WORKS:
        phase = phase.strip().lower().replace(" ", "")
        if phase not in ("1ф", "3ф"):
            return None
        return f"{base} {phase}"
    return base


def _act_priority(act_type: str) -> int:
    return ACT_PRIORITY.get((act_type or "").strip(), -1)


def _nonempty_count(row: dict) -> int:
    return sum(1 for value in row.values() if value not in (None, ""))


def _merge_duplicates(rows: list[dict]) -> tuple[list[dict], int]:
    # Один ЭО/дата может иметь несколько ПУ (законно). Различаем их номером ПУ;
    # код ТУ — только фолбэк, если номер ПУ вдруг пуст.
    grouped: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    passthrough: list[dict] = []
    for row in rows:
        if row.get("eo_number") and row.get("act_date"):
            meter_key = (row.get("meter_number") or row.get("tu_code") or "").strip()
            grouped[(row["eo_number"], row["act_date"], meter_key)].append(row)
        else:
            passthrough.append(row)

    merged = list(passthrough)
    merged_count = 0
    for group in grouped.values():
        if len(group) == 1:
            merged.append(group[0])
            continue
        group.sort(
            key=lambda r: (
                -_act_priority(r.get("act_type", "")),
                -_nonempty_count(r),
                r.get("source_row") or 0,
            )
        )
        primary = dict(group[0])
        for candidate in group[1:]:
            for field, value in candidate.items():
                if field in {"source_row", "source_department"}:
                    continue
                if primary.get(field) in (None, "") and value not in (None, ""):
                    primary[field] = value
        merged.append(primary)
        merged_count += len(group) - 1
    merged.sort(key=lambda r: r.get("source_row") or 0)
    return merged, merged_count


def _apply_region_fallbacks(rows: list[dict]) -> tuple[list[dict], int, int]:
    """ФЛ без региона: регион по префиксу ЭО до \\; затем шесть отделений → ЛО."""
    prefix_regions: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        eo = (row.get("eo_number") or "").strip()
        region = (row.get("region") or "").strip()
        if "\\" in eo and region:
            prefix = eo.split("\\", 1)[0].strip()
            if prefix:
                prefix_regions[prefix].add(region)

    by_prefix = 0
    by_department = 0
    for row in rows:
        if (row.get("region") or "").strip():
            continue
        eo = (row.get("eo_number") or "").strip()
        if "\\" in eo:
            prefix = eo.split("\\", 1)[0].strip()
            regions = prefix_regions.get(prefix, set())
            if len(regions) == 1:
                row["region"] = next(iter(regions))
                by_prefix += 1
                continue
        department = (row.get("department") or "").strip()
        region = REGION_BY_DEPARTMENT.get(department)
        if region:
            row["region"] = region
            by_department += 1
    return rows, by_prefix, by_department


def parse_balances_workbook(content: bytes, users: list[dict], work_norms: dict[str, int] | None = None) -> dict[str, Any]:
    """Разбирает файл Балансов и возвращает строки + статистику отсева."""
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        all_rows = [list(row) for row in ws.iter_rows(values_only=True)]
    except Exception as exc:
        raise ValueError("Не удалось прочитать Excel-файл") from exc

    if not all_rows:
        raise ValueError("В файле нет строк")

    header_idx = None
    headers: list[str] = []
    for idx, row in enumerate(all_rows):
        candidate = [_norm_header(cell) for cell in row]
        if "тип акта" in candidate and "вид работ" in candidate and "исполнитель" in candidate:
            header_idx = idx
            headers = candidate
            break
    if header_idx is None:
        raise ValueError("Не найдена строка заголовков (нужны «Тип акта», «Вид работ», «Исполнитель»)")

    header_pos = {name: pos for pos, name in enumerate(headers) if name}
    positions = {field: header_pos.get(_norm_header(header)) for field, header in FIELD_HEADERS.items()}
    missing = [header for field, header in FIELD_HEADERS.items() if positions.get(field) is None]
    if missing:
        raise ValueError("В файле не найдены колонки: " + ", ".join(missing))

    exact, by_sf, by_initials = _user_index(users)

    total_rows = 0
    with_act = 0
    matched = 0
    skipped_no_act = 0
    skipped_unmatched = 0
    skipped_unsupported = 0
    unmatched_names: Counter = Counter()
    unsupported_works: Counter = Counter()
    phase_rows: list[dict] = []

    for source_row, row in enumerate(all_rows[header_idx + 1:], start=header_idx + 2):
        if not any(cell not in (None, "") for cell in row):
            continue
        total_rows += 1

        def value(field: str) -> Any:
            pos = positions.get(field)
            return row[pos] if pos is not None and pos < len(row) else None

        act_type = _text(value("act_type"))
        if not act_type:
            skipped_no_act += 1
            continue
        with_act += 1

        executor_name = _text(value("executor"))
        user = _match_user(executor_name, exact, by_sf, by_initials)
        if user is None:
            skipped_unmatched += 1
            unmatched_names[executor_name] += 1
            continue

        work_type = _text(value("work_type"))
        phase = _text(value("phase")).lower().replace(" ", "")
        if act_type == "Акт недопуска":
            task_report = "Недопуск без уведомления"
        else:
            task_report = _parse_work_report(work_type, phase)
        if task_report is None:
            skipped_unsupported += 1
            unsupported_works[work_type] += 1
            continue
        co_executors = _text(value("co_executors")) if task_report in COEXECUTOR_REQUIRED_WORKS else ""

        subject = _text(value("fl_yul"))
        contract = _text(value("contract"))
        eo_code = _text(value("eo_code"))
        eo_number = contract if subject == "ФЛ" else eo_code if subject == "ЮЛ" else ""
        source_department = _text(value("source_department"))
        address = _text(value("address"))
        tu_code = _text(value("tu_code"))
        meter_number = _text(value("meter_number"))
        region = region_from(None, address) or ""
        base_norm = (work_norms or {}).get(task_report)
        norm = (
            base_norm + int((work_norms or {}).get(ALCOR_KEY, 0))
            if base_norm is not None else None
        )
        row_data = {
            "source_row": source_row,
            "source_department": source_department,
            "district": _text(value("district")),
            "route_number": _text(value("route_number")),
            "executor": executor_name,
            "co_executors": co_executors,
            "act_type": act_type,
            "act_date": _date_iso(value("act_date")),
            "planned_date": _date_iso(value("planned_date")),
            "fl_yul": subject,
            "address": address,
            "eo_number": eo_number,
            "tu_code": tu_code,
            "meter_number": meter_number,
            "phase": phase,
            "work_type": work_type,
            "region": region,
            "grid": BRANCH_BY_DEPARTMENT.get(source_department, ""),
            "task_report": task_report,
            "norm": norm,
            "department": user.get("dept") or "",
            "locale": user.get("locale") or "",
        }
        phase_rows.append(row_data)
        matched += 1

    deduped, duplicates_merged = _merge_duplicates(phase_rows)
    deduped, region_by_prefix, region_by_department = _apply_region_fallbacks(deduped)
    empty_eo_rows = [r["source_row"] for r in deduped if not r.get("eo_number")]
    empty_region_rows = [r["source_row"] for r in deduped if not r.get("region")]
    return {
        "rows": deduped,
        "rows_total": total_rows,
        "rows_with_act": with_act,
        "rows_matched": matched,
        "rows_imported": len(deduped),
        "duplicates_merged": duplicates_merged,
        "skipped_no_act": skipped_no_act,
        "skipped_unmatched_executor": skipped_unmatched,
        "unmatched_executors": sorted(unmatched_names),
        "skipped_unsupported_work": skipped_unsupported,
        "unsupported_works": dict(unsupported_works),
        "empty_eo_rows": empty_eo_rows,
        "empty_region_rows": empty_region_rows,
        "region_fallback_prefix": region_by_prefix,
        "region_fallback_department": region_by_department,
        "unmatched_by_name": dict(unmatched_names),
    }


async def ensure_balances_schema(session) -> None:
    await session.execute(text("CREATE TABLE IF NOT EXISTS mobnuis (" + ", ".join(
        f"{name} {kind}" for name, kind in _MOBNUIS_COLUMNS
    ) + ")"))
    cols = {r[1] for r in (await session.execute(text("PRAGMA table_info('mobnuis')"))).all()}
    if "eo_code" in cols:
        await session.execute(text("ALTER TABLE mobnuis DROP COLUMN eo_code"))
    if "norm" not in cols:
        await session.execute(text("ALTER TABLE mobnuis ADD COLUMN norm INTEGER"))
    if "tu_code" not in cols:
        await session.execute(text("ALTER TABLE mobnuis ADD COLUMN tu_code TEXT"))
    if "meter_number" not in cols:
        await session.execute(text("ALTER TABLE mobnuis ADD COLUMN meter_number TEXT"))
    if "status" not in cols:
        await session.execute(text("ALTER TABLE mobnuis ADD COLUMN status TEXT"))
    if "planned_date" not in cols:
        await session.execute(text("ALTER TABLE mobnuis ADD COLUMN planned_date TEXT"))
    if "fl_yul" not in cols:
        await session.execute(text("ALTER TABLE mobnuis ADD COLUMN fl_yul TEXT"))
    if "duplicate_of" not in cols:
        await session.execute(text("ALTER TABLE mobnuis ADD COLUMN duplicate_of TEXT"))
    # Старая таблица имела UNIQUE(eo_number, act_date). Для двух ПУ это
    # неверно — пересобираем таблицу с сохранением строк.
    indexes = (await session.execute(text("PRAGMA index_list('mobnuis')"))).all()
    if any(row[2] and row[3] == "u" for row in indexes):
        await session.execute(text("ALTER TABLE mobnuis RENAME TO mobnuis_legacy"))
        await session.execute(text(_mobnuis_create_sql()))
        names = ", ".join(name for name, _ in _MOBNUIS_COLUMNS)
        await session.execute(text(
            f"INSERT INTO mobnuis ({names}) SELECT {names} FROM mobnuis_legacy"))
        await session.execute(text("DROP TABLE mobnuis_legacy"))
    for index, column in (
        ("ix_mobnuis_eo", "eo_number"),
        ("ix_mobnuis_reestr", "reestr_number"),
        ("ix_mobnuis_dept", "department"),
    ):
        await session.execute(text(
            f"CREATE INDEX IF NOT EXISTS {index} ON mobnuis ({column})"))
    await session.execute(text("DROP INDEX IF EXISTS ux_mobnuis_eo_act_meter"))
    await session.execute(text(
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_mobnuis_eo_act_meter "
        "ON mobnuis (eo_number, act_date, "
        "COALESCE(NULLIF(TRIM(meter_number), ''), NULLIF(TRIM(tu_code), ''), '')) "
        "WHERE TRIM(COALESCE(report, '')) = ''"))
    await session.execute(text(
        "UPDATE mobnuis SET status = CASE "
        "WHEN TRIM(COALESCE(reestr_number, '')) <> '' "
        "AND TRIM(reestr_number) <> 'Отклонён' THEN 'Отправлено' "
        "ELSE 'Выполнено' END "
        "WHERE status IS NULL OR TRIM(status) = ''"))


async def _insert_balance_row(session, row: dict, loaded_at: str) -> None:
    await session.execute(text(
        "INSERT INTO mobnuis (source_row, source_department, district, route_number, "
        "executor, co_executors, act_type, act_date, planned_date, fl_yul, address, eo_number, tu_code, meter_number, phase, "
        "work_type, region, grid, task_report, norm, department, locale, status, loaded_at) "
        "VALUES (:source_row, :source_department, :district, :route_number, :executor, "
        ":co_executors, :act_type, :act_date, :planned_date, :fl_yul, :address, :eo_number, :tu_code, :meter_number, :phase, "
        ":work_type, :region, :grid, :task_report, :norm, :department, :locale, :status, :loaded_at)"),
        {**row, "loaded_at": loaded_at, "status": row.get("status") or "Выполнено"},
    )


async def replace_balances(session, rows: list[dict], filename: str, now: datetime) -> int:
    await ensure_balances_schema(session)
    await session.execute(text("DELETE FROM mobnuis"))
    loaded_at = now.strftime("%Y-%m-%d %H:%M:%S")
    for row in rows:
        await _insert_balance_row(session, row, loaded_at)
    await session.commit()
    return len(rows)


async def merge_balances(session, rows: list[dict], now: datetime) -> dict:
    """Мердж без удаления: обновить строки без отчёта, новые добавить рядом.

    Строки с заполненным report не трогаются: для них добавляется новая строка
    с тем же ключом, поэтому дубли отчётных строк разрешены.
    """
    await ensure_balances_schema(session)
    by_source = {
        int(row["source_row"]): row
        for row in rows
        if row.get("source_row") is not None
    }
    existing = (await session.execute(text(
        "SELECT id, source_row, report, co_executors, duplicate_of FROM mobnuis"))).mappings().all()
    existing_by_source: dict[int, list[dict]] = defaultdict(list)
    reported_kept = 0
    for item in existing:
        if (item["report"] or "").strip():
            reported_kept += 1
        if item["source_row"] is not None:
            existing_by_source[int(item["source_row"])].append(dict(item))

    inserted = updated = reported_duplicates = 0
    loaded_at = now.strftime("%Y-%m-%d %H:%M:%S")
    update_fields = (
        "source_department", "district", "route_number", "executor", "act_type",
        "act_date", "planned_date", "fl_yul", "address", "eo_number", "tu_code", "meter_number", "phase",
        "work_type", "region", "grid", "task_report", "norm", "department",
        "locale", "loaded_at",
    )
    for row in rows:
        source_row = row.get("source_row")
        source_key = int(source_row) if source_row is not None else None
        candidates = existing_by_source.get(source_key, []) if source_key is not None else []
        unreported = [item for item in candidates if not (item["report"] or "").strip()]
        if unreported:
            target = unreported[0]
            fields = list(update_fields)
            if (target.get("duplicate_of") or "").strip():
                fields = [f for f in fields if f != "task_report"]
            params = {field: row.get(field) for field in fields}
            params["loaded_at"] = loaded_at
            sets = [f"{field} = :{field}" for field in fields]
            if not (target["co_executors"] or "").strip() and row.get("co_executors"):
                sets.append("co_executors = :co_executors")
                params["co_executors"] = row["co_executors"]
            params["id"] = target["id"]
            await session.execute(text(
                f"UPDATE mobnuis SET {', '.join(sets)} WHERE id = :id"), params)
            updated += 1
            continue

        await _insert_balance_row(session, row, loaded_at)
        inserted += 1
        if candidates:
            reported_duplicates += 1

    unmatched = (
        set(existing_by_source) - set(by_source) if existing_by_source else set()
    )
    await session.commit()
    return {
        "rows_inserted": inserted,
        "rows_updated": updated,
        "reported_duplicates": reported_duplicates,
        "reported_kept": reported_kept,
        "unmatched_existing": len(unmatched),
    }


async def read_users(session) -> list[dict]:
    result = await session.execute(text(
        "SELECT id, full_name, executor_name, dept, locale FROM users"))
    return [dict(row._mapping) for row in result]


async def read_work_norms(session) -> dict[str, int]:
    rows = (await session.execute(text(
        "SELECT short, MIN(norm) AS norm FROM work_catalog "
        "WHERE customer = 'РЛЭ' AND short IS NOT NULL AND TRIM(short) <> '' "
        "GROUP BY short"))).mappings().all()
    result = {r["short"]: int(r["norm"]) for r in rows if r["norm"] is not None}
    alcor = (await session.execute(text(
        "SELECT norm FROM work_catalog WHERE short = :short OR title = :short LIMIT 1"),
        {"short": ALCOR_TITLE})).scalar()
    result[ALCOR_KEY] = int(alcor or 0)
    return result


async def read_workers(session) -> list[dict]:
    """Все линейные работники (инженеры/контролёры), без фильтра по роли."""
    rows = (await session.execute(text(
        "SELECT full_name, dept, position FROM users "
        "WHERE position IN ('Инженер 1 категории', 'Инженер 2 категории', 'Контролёр') "
        "ORDER BY dept, full_name"))).mappings().all()
    return [dict(r) for r in rows]
