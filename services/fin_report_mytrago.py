"""Финотчёт «вне Алькора»: MytraGo + РКС + Балансы.

Источники:
- MytraGo: owntask + последний rks_mobile_reports;
- РКС: rks_task + последний rks_mobile_reports;
- Балансы: mobnuis.

Повторяет логику старого «Отчёты → Финотчёт»: периоды, плашки, раскладка
по видам работ/отделениям, формирование/дополнение/откат и разногласия.
Архив и скачивание сюда пока не входят.
"""
from __future__ import annotations

import asyncio
import calendar
import io
import json
import re
import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any

from openpyxl import Workbook
from sqlalchemy import text

from services.address import region_from
from services.balances import ensure_balances_schema
from services.rks import normalize_report_work_type
from services.rks_grids import resolve_grid

SOURCE_CUSTOMER = {"mytrago": "РЛЭ", "rks": "РЛЭ", "balances": "РЛЭ"}
SOURCE_LABELS = {"mytrago": "MytraGo", "rks": "РКС", "balances": "Балансы"}


async def ensure_mytrago_fin_schema(sand_session) -> None:
    own_cols = {r[1] for r in (await sand_session.execute(text(
        "PRAGMA table_info('owntask')"))).all()}
    if own_cols and "report" not in own_cols:
        await sand_session.execute(text("ALTER TABLE owntask ADD COLUMN report TEXT"))
    rks_cols = {r[1] for r in (await sand_session.execute(text(
        "PRAGMA table_info('rks_task')"))).all()}
    if rks_cols and "report" not in rks_cols:
        await sand_session.execute(text("ALTER TABLE rks_task ADD COLUMN report TEXT"))
    await sand_session.execute(text(
        "CREATE TABLE IF NOT EXISTS mytrago_discrepancies_log ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT, payload TEXT, created_at TEXT)"
    ))
    await sand_session.commit()


def _money(value: float) -> float:
    return round(value or 0.0, 2)


def _reestr_ok(value: Any) -> bool:
    text_value = str(value or "").strip()
    return bool(text_value) and text_value != "Отклонён"


def _period_fmt(period: str) -> str:
    return (period or "").strip().replace("-", " ")


def _period_end(period: str) -> str:
    year, month = (int(x) for x in period.strip().replace(" ", "-").split("-"))
    return f"{year:04d}-{month:02d}-{calendar.monthrange(year, month)[1]:02d}"


def _add_month(year: int, month: int, delta: int) -> tuple[int, int]:
    month += delta
    while month < 1:
        month += 12
        year -= 1
    while month > 12:
        month -= 12
        year += 1
    return year, month


async def _device_users(sand_session, db_session) -> tuple[dict[str, dict], dict[str, dict]]:
    devices = (await sand_session.execute(text(
        "SELECT device_id, user_id FROM rks_devices"))).mappings().all()
    users = (await db_session.execute(text(
        "SELECT id, full_name, dept, locale FROM users"))).mappings().all()
    by_id = {u["id"]: dict(u) for u in users}
    by_name = {
        str(u["full_name"] or "").strip().lower(): dict(u)
        for u in users if u["full_name"]
    }
    return {
        d["device_id"]: by_id[d["user_id"]]
        for d in devices if d["user_id"] in by_id
    }, by_name


async def _price_maps(db_session) -> tuple[dict[str, float], set[str]]:
    work_rows = (await db_session.execute(text(
        "SELECT short, title, kind, price FROM work_catalog"))).mappings().all()
    carte_rows = (await db_session.execute(text(
        "SELECT title, kind, price FROM carte"))).mappings().all()

    def number(value: Any) -> float | None:
        text_value = str(value if value is not None else "").strip().replace(" ", "").replace(",", ".")
        if not text_value:
            return None
        try:
            return float(text_value)
        except ValueError:
            return None

    prices: dict[str, float] = {}
    base: set[str] = set()
    for row in work_rows:
        price = number(row["price"])
        for key in (row["short"], row["title"]):
            if key:
                if price is not None:
                    prices[str(key)] = price
                if row["kind"] == "base":
                    base.add(str(key))
    for row in carte_rows:
        if not row["title"]:
            continue
        price = number(row["price"])
        if price is not None and str(row["title"]) not in prices:
            prices[str(row["title"])] = price
        if row["kind"] == "base":
            base.add(str(row["title"]))
    return prices, base


def _subject_for(row: dict[str, Any]) -> str:
    region = str(row.get("region") or "").strip().lower()
    if "санкт-петербург" in region or "спб" in region:
        return "СПб"
    if "ленинград" in region or region in ("ло", "ленинградская обл."):
        return "ЛО"
    value = region_from(
        str(row.get("municipal_district") or row.get("district") or ""),
        str(row.get("address") or ""),
    )
    return value or "ЛО"


def _item(
    row: dict[str, Any], source: str, user: dict | None, prices: dict[str, float],
    base_works: set[str],
) -> dict[str, Any]:
    item = dict(row)
    item["source"] = source
    item["source_label"] = SOURCE_LABELS[source]
    item["customer"] = SOURCE_CUSTOMER[source]
    item["customer_key"] = "rks" if source == "rks" else "rle"
    task_report = normalize_report_work_type(
        item.get("report_task_report"), item.get("work_type"), item.get("task_type"),
        item.get("phase"), item.get("network_object_type"),
    )
    item["task_report"] = task_report
    item["is_base"] = bool(task_report and task_report in base_works)
    item["price"] = float(prices.get(task_report, 0.0)) if task_report else 0.0
    item["reestr_ok"] = _reestr_ok(item.get("reestr_number"))
    if source == "balances":
        item["reestr_ok"] = item["reestr_ok"] and str(item.get("status") or "") == "Отправлено"
    item["done_day"] = (
        item.get("done_day") or (str(item.get("submitted_at") or "")[:10] or None)
    )
    item["org"] = (user or {}).get("dept") or item.get("department") or "(без отделения)"
    item["locale"] = (user or {}).get("locale") or item.get("locale") or "(без локали)"
    item["executor"] = (
        (user or {}).get("full_name") or item.get("executor")
        or item.get("assignee") or None
    )
    item["subject"] = _subject_for(item)
    branch = str(item.get("grid") or "").strip()
    if not branch and source == "rks":
        branch = resolve_grid(
            str(item.get("address") or ""),
            str(item.get("admin_district") or item.get("admin_rayon")
                or item.get("municipal_district") or ""),
        )[0] or ""
    item["branch"] = branch or "-"
    return item


async def fetch_mytrago_rows(sand_session, db_session) -> list[dict[str, Any]]:
    """Все завершённые MytraGo/РКС и все Балансы с последними отчётами."""
    await ensure_mytrago_fin_schema(sand_session)
    device_users, users_by_name = await _device_users(sand_session, db_session)
    prices, base_works = await _price_maps(db_session)

    own_rows = (await sand_session.execute(text(
        "SELECT o.id, o.task_number, o.status, o.customer, o.department, o.assignee, "
        "o.report, o.reestr_number, o.reestr_date, o.work_type, o.task_type, o.phase, "
        "o.contract_number AS eo_number, o.meter_model AS meter_type, "
        "o.meter_serial AS meter_number, o.region, o.district, o.address, o.grid, "
        "r.task_report AS report_task_report, r.network_object_type, "
        "r.done_day, r.device_id, r.submitted_at "
        "FROM owntask o "
        "LEFT JOIN rks_mobile_reports r ON r.rowid = ("
        "SELECT r2.rowid FROM rks_mobile_reports r2 WHERE r2.task_number = o.task_number "
        "ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1) "
        "WHERE o.status IN ('Выполнено', 'Отправлено') "
        "AND COALESCE(TRIM(o.duplicate_of), '') = '' ORDER BY o.id"))).mappings().all()

    rks_rows = (await sand_session.execute(text(
        "SELECT t.id, t.task_number, t.status, t.customer, c.department, t.assignee, "
        "t.report, t.reestr_number, t.reestr_date, t.work_type, t.task_type, p.phase, "
        "p.region, p.municipal_district, p.address, t.grid, "
        "p.admin_district, p.admin_rayon, "
        "COALESCE(NULLIF(TRIM(c.energy_object_code), ''), c.contract_number) AS eo_number, "
        "p.meter_serial AS meter_number, p.phase AS meter_type, "
        "r.task_report AS report_task_report, r.network_object_type, "
        "r.done_day, r.device_id, r.submitted_at "
        "FROM rks_task t "
        "JOIN rks_consumer_point p ON p.id = t.point_id "
        "JOIN rks_consumer c ON c.id = p.consumer_id "
        "LEFT JOIN rks_mobile_reports r ON r.rowid = ("
        "SELECT r2.rowid FROM rks_mobile_reports r2 WHERE r2.task_number = t.task_number "
        "ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1) "
        "WHERE t.status IN ('Выполнено', 'Отправлено') "
        "AND COALESCE(TRIM(t.duplicate_of), '') = '' ORDER BY t.id"))).mappings().all()

    await ensure_balances_schema(db_session)
    balances_rows = (await db_session.execute(text(
        "SELECT id, eo_number, meter_number, phase, phase AS meter_type, "
        "executor, department, locale, task_report, act_date, "
        "report, reestr_number, reestr_date, status, work_type, "
        "region, district, address, grid "
        "FROM mobnuis WHERE COALESCE(TRIM(duplicate_of), '') = '' ORDER BY id"
    ))).mappings().all()

    out: list[dict[str, Any]] = []
    for row in own_rows:
        user = device_users.get(row.get("device_id"))
        if user is None and row.get("assignee"):
            user = users_by_name.get(str(row["assignee"]).strip().lower())
        out.append(_item(dict(row), "mytrago", user, prices, base_works))
    for row in rks_rows:
        user = device_users.get(row.get("device_id"))
        if user is None and row.get("assignee"):
            user = users_by_name.get(str(row["assignee"]).strip().lower())
        out.append(_item(dict(row), "rks", user, prices, base_works))
    for row in balances_rows:
        user = users_by_name.get(str(row.get("executor") or "").strip().lower())
        balance_row = dict(row)
        balance_row["report_task_report"] = balance_row.get("task_report")
        balance_row["done_day"] = balance_row.get("act_date")
        item = _item(balance_row, "balances", user, prices, base_works)
        item["task_number"] = None
        out.append(item)
    return out


def _scope(rows: list[dict[str, Any]], period: str, has_report: bool) -> list[dict[str, Any]]:
    fmt = _period_fmt(period)
    if period and has_report:
        return [r for r in rows if _period_fmt(r.get("report") or "") == fmt]
    return [r for r in rows if not (r.get("report") or "").strip()]


def _card(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_locale: dict[str, int] = defaultdict(int)
    for row in rows:
        by_locale[row["locale"]] += 1
    return {
        "total": len(rows),
        "by_locale": [
            {"locale": locale, "count": count}
            for locale, count in sorted(by_locale.items(), key=lambda x: (-x[1], x[0]))
        ],
        "cost": _money(sum(r["price"] for r in rows)),
    }


def build_mytrago_fin(rows: list[dict[str, Any]], period: str, has_report: bool) -> dict[str, Any]:
    scoped = _scope(rows, period, has_report)
    completed = scoped
    without = [r for r in completed if r["is_base"] and not r["reestr_ok"]]
    ready = [r for r in completed if r["reestr_ok"]]
    base_rows = [r for r in completed if r["is_base"]]
    by_type: dict[str, int] = defaultdict(int)
    for row in base_rows:
        by_type[row["task_report"]] += 1
    cost_rle = sum(r["price"] for r in base_rows if r["customer_key"] == "rle")
    cost_rks = sum(r["price"] for r in base_rows if r["customer_key"] == "rks")
    return {
        "cards": {
            "completed": _card(completed),
            "without_reestr": _card(without),
            "ready": _card(ready),
        },
        "work_types": [
            {"label": label, "count": count}
            for label, count in sorted(by_type.items(), key=lambda x: (-x[1], x[0]))
        ],
        "total_cost": _money(sum(r["price"] for r in base_rows)),
        "cost_rle": _money(cost_rle),
        "cost_rks": _money(cost_rks),
    }


def build_mytrago_depts(rows: list[dict[str, Any]], period: str, has_report: bool):
    scoped = _scope(rows, period, has_report)
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in scoped:
        grouped[row["org"]].append(row)

    if has_report:
        result = []
        for org, group in grouped.items():
            total = len(group)
            successful = sum(1 for r in group if r["reestr_ok"])
            result.append({
                "org": org, "total": total, "successful": successful,
                "unsuccessful": total - successful, "done": 0, "nedopusk": 0,
                "not_closed": 0, "sum": _money(sum(r["price"] for r in group)),
            })
        result.sort(key=lambda row: row["org"])
        total = {
            "org": "Итого",
            "total": sum(r["total"] for r in result),
            "successful": sum(r["successful"] for r in result),
            "unsuccessful": sum(r["unsuccessful"] for r in result),
            "done": 0, "nedopusk": 0, "not_closed": 0,
            "sum": _money(sum(r["sum"] for r in result)),
        }
        return {"rows": result, "total": total}

    result = []
    for org, group in grouped.items():
        done_rows = [r for r in group if r["task_report"]]
        done = len(done_rows)
        if not done:
            continue
        result.append({
            "org": org, "total": 0, "successful": 0, "unsuccessful": 0,
            "done": done,
            "nedopusk": sum(1 for r in done_rows if str(r["task_report"]).startswith("Недопуск")),
            "not_closed": sum(1 for r in done_rows if not r["reestr_ok"]),
            "sum": _money(sum(r["price"] for r in done_rows)),
        })
    result.sort(key=lambda row: row["org"])
    total = {
        "org": "Итого", "total": 0, "successful": 0, "unsuccessful": 0,
        "done": sum(r["done"] for r in result),
        "nedopusk": sum(r["nedopusk"] for r in result),
        "not_closed": sum(r["not_closed"] for r in result),
        "sum": _money(sum(r["sum"] for r in result)),
    }
    return {"rows": result, "total": total}


def build_mytrago_periods(rows: list[dict[str, Any]], now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now()
    reports = sorted({
        _period_fmt(r["report"]) for r in rows
        if re.fullmatch(r"\d{4} \d{2}", _period_fmt(r["report"] or ""))
    })
    done_months = sorted({
        str(r.get("done_day") or "")[:7] for r in rows
        if re.fullmatch(r"\d{4}-\d{2}", str(r.get("done_day") or "")[:7])
    })
    first_report = reports[0] if reports else (
        done_months[0].replace("-", " ") if done_months else None
    )
    last_report = reports[-1] if reports else None

    if last_report:
        y, m = (int(x) for x in last_report.split(" "))
        fy, fm = _add_month(y, m, 1)
    elif done_months:
        y, m = (int(x) for x in done_months[-1].split("-"))
        fy, fm = y, m
    else:
        fy, fm = now.year, now.month
    default = f"{fy:04d}-{fm:02d}"

    months: list[tuple[int, int]] = []
    y, m = fy, fm
    while len(months) < 6:
        if first_report:
            first_y, first_m = (int(x) for x in first_report.split(" "))
            if (y, m) < (first_y, first_m):
                break
        months.append((y, m))
        y, m = _add_month(y, m, -1)
        if not first_report and len(months) >= 1:
            break

    periods = []
    for y, m in months:
        value = f"{y:04d}-{m:02d}"
        has_rows = any(str(r.get("done_day") or "")[:7] == value for r in rows)
        if value == default:
            category = "current"
        elif _period_fmt(value) == last_report:
            category = "previous"
        else:
            category = "old"
        periods.append({
            "value": value,
            "has_rows": has_rows,
            "is_current": value == default,
            "is_archived": False,
            "category": category,
            "can_form": (y, m) <= (now.year, now.month),
        })
    return {"periods": periods, "default": default}


def _allowed_sources(customer: str) -> set[str]:
    value = (customer or "").strip().upper()
    if value == "РКС":
        return {"rks"}
    if value == "РЛЭ":
        return {"mytrago", "balances"}
    if value == "ПСК":
        return set()
    return {"mytrago", "rks", "balances"}


def supplement_candidates(rows: list[dict[str, Any]], period: str, customer: str = "") -> list[dict[str, Any]]:
    end = _period_end(period)
    allowed = _allowed_sources(customer)
    return [
        r for r in rows
        if r["source"] in allowed
        and r.get("status") == "Отправлено"
        and not (r.get("report") or "").strip()
        and r.get("done_day") and str(r["done_day"]) <= end
        and r["reestr_ok"]
    ]


async def add_tasks_to_period(sand_session, db_session, period: str, customer: str = "") -> dict[str, Any]:
    await ensure_mytrago_fin_schema(sand_session)
    rows = await fetch_mytrago_rows(sand_session, db_session)
    candidates = supplement_candidates(rows, period, customer)
    fmt = _period_fmt(period)
    by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in candidates:
        by_source[row["source"]].append(row)

    for source in ("mytrago", "rks"):
        group = by_source.get(source) or []
        if not group:
            continue
        table = "owntask" if source == "mytrago" else "rks_task"
        ids = [r["id"] for r in group]
        names = ", ".join(f":id{i}" for i in range(len(ids)))
        await sand_session.execute(text(
            f"UPDATE {table} SET report = :period WHERE id IN ({names})"),
            {"period": fmt, **{f"id{i}": value for i, value in enumerate(ids)}})
    if by_source.get("balances"):
        ids = [r["id"] for r in by_source["balances"]]
        names = ", ".join(f":id{i}" for i in range(len(ids)))
        await db_session.execute(text(
            f"UPDATE mobnuis SET report = :period WHERE id IN ({names})"),
            {"period": fmt, **{f"id{i}": value for i, value in enumerate(ids)}})
        await db_session.commit()
    await sand_session.commit()
    keys = [
        r.get("task_number") or r.get("eo_number") or str(r["id"])
        for r in candidates
    ]
    return {
        "success": True, "period": fmt, "updated": len(candidates),
        "keys": keys, "task_numbers": keys,
    }


async def supplement_period(sand_session, db_session, period: str, customer: str = "") -> dict[str, Any]:
    return await add_tasks_to_period(sand_session, db_session, period, customer)


MONTH_NAMES = (
    "январь", "февраль", "март", "апрель", "май", "июнь",
    "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь",
)
ALCOR_REPORT_HEADERS = (
    "Источник", "Номер ЭО", "Тип ПУ", "Номер ПУ", "Номер задания", "Заказчик",
    "Вид работ", "Субъект", "Филиал", "Номер реестра", "Дата реестра",
)
ALCOR_COLUMN_WIDTHS = {
    "A": 12.0, "B": 20.0, "C": 20.0, "D": 24.0, "E": 28.0, "F": 10.63,
    "G": 25.54, "H": 10.0, "I": 9.63, "J": 16.27, "K": 14.45,
}


def alkor_report_filename(period: str, prefix: str = "ВнеАлькор") -> str:
    year, month = (int(x) for x in period.strip().replace(" ", "-").split("-"))
    return f"ЛО_{prefix}_{MONTH_NAMES[month - 1]}_{year}.xlsx"


def unified_report_filename(period: str) -> str:
    """Имя общего файла финотчёта: «ЛО <месяц> без 1С.xlsx»."""
    _, month = (int(x) for x in period.strip().replace(" ", "-").split("-"))
    return f"ЛО {MONTH_NAMES[month - 1]} без 1С.xlsx"


def build_alkor_format_xlsx(rows: list[dict[str, Any]]) -> bytes:
    """XLSX в формате отчёта Алькора: Источник, Номер ЭО + текущие колонки."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(list(ALCOR_REPORT_HEADERS))
    for row in rows:
        ws.append([
            row.get("source_label") or row.get("source") or "",
            row.get("eo_number") or "",
            row.get("meter_type") or row.get("phase") or "",
            row.get("meter_number") or "",
            str(row.get("task_number") or row.get("id") or ""),
            row.get("customer") or "",
            row.get("task_report") or "",
            row.get("subject") or "",
            row.get("branch") or "-",
            row.get("reestr_number") or "",
            str(row.get("reestr_date") or ""),
        ])
    for col, width in ALCOR_COLUMN_WIDTHS.items():
        ws.column_dimensions[col].width = width
    ws.auto_filter.ref = f"A1:K{max(ws.max_row, 1)}"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


async def download_period(sand_session, db_session, period: str) -> dict[str, Any]:
    """Добавляет «Отправлено» с реестром в период и отдаёт xlsx."""
    await ensure_mytrago_fin_schema(sand_session)
    fmt = _period_fmt(period)
    added = await add_tasks_to_period(sand_session, db_session, period)
    rows = await fetch_mytrago_rows(sand_session, db_session)
    report_rows = [
        r for r in rows
        if _period_fmt(r.get("report") or "") == fmt and r.get("reestr_ok")
    ]
    if not report_rows:
        raise ValueError("Нет заданий со статусом «Отправлено» и реестром для отчёта")
    data = await asyncio.to_thread(build_alkor_format_xlsx, report_rows)
    return {
        "data": data,
        "filename": alkor_report_filename(period),
        "added": added["updated"],
        "rows": len(report_rows),
    }


async def rollback_period(sand_session, db_session, period: str) -> dict[str, Any]:
    await ensure_mytrago_fin_schema(sand_session)
    fmt = _period_fmt(period)
    own = await sand_session.execute(text(
        "UPDATE owntask SET report = NULL WHERE report = :period"), {"period": fmt})
    rks = await sand_session.execute(text(
        "UPDATE rks_task SET report = NULL WHERE report = :period"), {"period": fmt})
    bal = await db_session.execute(text(
        "UPDATE mobnuis SET report = NULL WHERE report = :period"), {"period": fmt})
    await sand_session.commit()
    await db_session.commit()
    return {"success": True, "updated": (own.rowcount or 0) + (rks.rowcount or 0) + (bal.rowcount or 0)}


def _balance_id_from_key(key: str) -> int | None:
    value = (key or "").strip()
    lower = value.lower()
    for prefix in ("balance:", "bal:", "b:"):
        if lower.startswith(prefix):
            value = value[len(prefix):].strip()
            break
    return int(value) if value.isdigit() else None


async def discrepancies_update(
    sand_session, db_session, task_numbers: list[str], batch_id: str | None = None,
) -> dict[str, Any]:
    await ensure_mytrago_fin_schema(sand_session)
    await ensure_balances_schema(db_session)
    batch = batch_id or uuid.uuid4().hex
    keys = list(dict.fromkeys(str(t).strip() for t in task_numbers if str(t).strip()))
    snapshot: list[dict[str, Any]] = []
    not_found = 0
    for key in keys:
        handled = False

        row = (await sand_session.execute(text(
            "SELECT o.id, o.task_number, o.report, o.reestr_number, o.reestr_date, "
            "r.rowid AS report_rowid, r.task_report AS report_task_report "
            "FROM owntask o LEFT JOIN rks_mobile_reports r ON r.rowid = ("
            "SELECT r2.rowid FROM rks_mobile_reports r2 WHERE r2.task_number = o.task_number "
            "ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1) "
            "WHERE o.task_number = :key"), {"key": key})).mappings().first()
        if row is not None:
            handled = True
            snapshot.append({
                "source": "mytrago", "id": row["id"], "report": row["report"],
                "reestr_number": row["reestr_number"], "reestr_date": row["reestr_date"],
                "report_rowid": row["report_rowid"],
                "report_task_report": row["report_task_report"],
            })
            await sand_session.execute(text(
                "UPDATE owntask SET report = NULL, reestr_number = 'Отклонён', reestr_date = NULL "
                "WHERE id = :id"), {"id": row["id"]})
            if row["report_rowid"] is not None:
                await sand_session.execute(text(
                    "UPDATE rks_mobile_reports SET task_report = NULL WHERE rowid = :rowid"),
                    {"rowid": row["report_rowid"]})

        if not handled:
            row = (await sand_session.execute(text(
                "SELECT t.id, t.report, t.reestr_number, t.reestr_date, "
                "r.rowid AS report_rowid, r.task_report AS report_task_report "
                "FROM rks_task t LEFT JOIN rks_mobile_reports r ON r.rowid = ("
                "SELECT r2.rowid FROM rks_mobile_reports r2 WHERE r2.task_number = t.task_number "
                "ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1) "
                "WHERE t.task_number = :key"), {"key": key})).mappings().first()
            if row is not None:
                handled = True
                snapshot.append({
                    "source": "rks", "id": row["id"], "report": row["report"],
                    "reestr_number": row["reestr_number"], "reestr_date": row["reestr_date"],
                    "report_rowid": row["report_rowid"],
                    "report_task_report": row["report_task_report"],
                })
                await sand_session.execute(text(
                    "UPDATE rks_task SET report = NULL, reestr_number = 'Отклонён', reestr_date = NULL "
                    "WHERE id = :id"), {"id": row["id"]})
                if row["report_rowid"] is not None:
                    await sand_session.execute(text(
                        "UPDATE rks_mobile_reports SET task_report = NULL WHERE rowid = :rowid"),
                        {"rowid": row["report_rowid"]})

        if not handled:
            balance_id = _balance_id_from_key(key)
            if balance_id is not None:
                bal = (await db_session.execute(text(
                    "SELECT id, report, reestr_number, reestr_date, status, task_report "
                    "FROM mobnuis WHERE id = :id"), {"id": balance_id})).mappings().first()
                if bal is not None:
                    handled = True
                    snapshot.append({
                        "source": "balances", "id": bal["id"], "report": bal["report"],
                        "reestr_number": bal["reestr_number"], "reestr_date": bal["reestr_date"],
                        "status": bal["status"], "task_report": bal["task_report"],
                    })
                    await db_session.execute(text(
                        "UPDATE mobnuis SET report = NULL, reestr_number = 'Отклонён', "
                        "reestr_date = NULL, status = 'Выполнено', task_report = NULL "
                        "WHERE id = :id"), {"id": bal["id"]})

        if not handled:
            not_found += 1

    if snapshot:
        await sand_session.execute(text(
            "INSERT INTO mytrago_discrepancies_log (batch_id, payload, created_at) "
            "VALUES (:batch_id, :payload, :created_at)"),
            {"batch_id": batch, "payload": json.dumps(snapshot, ensure_ascii=False),
             "created_at": datetime.now().isoformat(timespec="seconds")})
    await sand_session.commit()
    await db_session.commit()
    return {"success": True, "updated": len(snapshot), "not_found": not_found, "batch_id": batch}


async def discrepancies_rollback(sand_session, db_session, batch_id: str | None = None) -> dict[str, Any]:
    await ensure_mytrago_fin_schema(sand_session)
    await ensure_balances_schema(db_session)
    if batch_id:
        row = (await sand_session.execute(text(
            "SELECT id, payload FROM mytrago_discrepancies_log WHERE batch_id = :batch_id "
            "ORDER BY id DESC LIMIT 1"), {"batch_id": batch_id})).mappings().first()
    else:
        row = (await sand_session.execute(text(
            "SELECT id, payload FROM mytrago_discrepancies_log ORDER BY id DESC LIMIT 1"))).mappings().first()
    if row is None:
        raise LookupError("Нет снимка для отката")
    restored = 0
    for prev in json.loads(row["payload"]):
        source = prev.get("source")
        if source in ("mytrago", "rks"):
            table = "owntask" if source == "mytrago" else "rks_task"
            await sand_session.execute(text(
                f"UPDATE {table} SET report = :report, reestr_number = :reestr_number, "
                "reestr_date = :reestr_date WHERE id = :id"),
                {"id": prev.get("id"), "report": prev.get("report"),
                 "reestr_number": prev.get("reestr_number"),
                 "reestr_date": prev.get("reestr_date")})
            if prev.get("report_rowid") is not None:
                await sand_session.execute(text(
                    "UPDATE rks_mobile_reports SET task_report = :task_report WHERE rowid = :rowid"),
                    {"task_report": prev.get("report_task_report"),
                     "rowid": prev.get("report_rowid")})
        elif source == "balances":
            await db_session.execute(text(
                "UPDATE mobnuis SET report = :report, reestr_number = :reestr_number, "
                "reestr_date = :reestr_date, status = :status, task_report = :task_report "
                "WHERE id = :id"),
                {"id": prev.get("id"), "report": prev.get("report"),
                 "reestr_number": prev.get("reestr_number"),
                 "reestr_date": prev.get("reestr_date"),
                 "status": prev.get("status"), "task_report": prev.get("task_report")})
        restored += 1
    await sand_session.execute(text(
        "DELETE FROM mytrago_discrepancies_log WHERE id = :id"), {"id": row["id"]})
    await sand_session.commit()
    await db_session.commit()
    return {"success": True, "restored": restored}


async def discrepancies_discard(sand_session, batch_id: str | None) -> None:
    await ensure_mytrago_fin_schema(sand_session)
    if not batch_id:
        raise ValueError("Нет batch_id")
    await sand_session.execute(text(
        "DELETE FROM mytrago_discrepancies_log WHERE batch_id = :batch_id"), {"batch_id": batch_id})
    await sand_session.commit()
