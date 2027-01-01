"""Финотчёт MytraGo по owntask + последним мобильным отчётам.

Повторяет логику старого «Отчёты → Финотчёт»: карусель периодов, плашки,
раскладка по видам работ/отделениям, формирование/дополнение/откат и
разногласия. Архив и скачивание сюда пока не входят.
"""
from __future__ import annotations

import calendar
import json
import re
import uuid
from collections import defaultdict
from datetime import date, datetime
from typing import Any

from sqlalchemy import text

from services.rks import normalize_report_work_type

COMPLETED_STATUSES = ("Выполнено", "Отправлено")


async def ensure_mytrago_fin_schema(sand_session) -> None:
    cols = {r[1] for r in (await sand_session.execute(text(
        "PRAGMA table_info('owntask')"))).all()}
    if cols and "report" not in cols:
        await sand_session.execute(text("ALTER TABLE owntask ADD COLUMN report TEXT"))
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


def _customer_key(value: Any) -> str:
    raw = str(value or "").strip().upper()
    if raw in ("РКС", "RKS"):
        return "rks"
    return "rle"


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


async def fetch_mytrago_rows(sand_session, db_session) -> list[dict[str, Any]]:
    """Все завершённые MytraGo-задания с последним отчётом."""
    await ensure_mytrago_fin_schema(sand_session)
    rows = (await sand_session.execute(text(
        "SELECT o.id, o.task_number, o.status, o.customer, o.department, o.assignee, "
        "o.report, o.reestr_number, o.reestr_date, o.work_type, o.task_type, o.phase, "
        "r.task_report AS report_task_report, r.network_object_type, "
        "r.done_day, r.device_id, r.submitted_at "
        "FROM owntask o "
        "LEFT JOIN rks_mobile_reports r ON r.rowid = ("
        "SELECT r2.rowid FROM rks_mobile_reports r2 WHERE r2.task_number = o.task_number "
        "ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1) "
        "WHERE o.status IN ('Выполнено', 'Отправлено') ORDER BY o.id"))).mappings().all()
    device_users, users_by_name = await _device_users(sand_session, db_session)
    prices, base_works = await _price_maps(db_session)

    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        user = device_users.get(item.get("device_id"))
        if user is None and item.get("assignee"):
            user = users_by_name.get(str(item["assignee"]).strip().lower())
        task_report = normalize_report_work_type(
            item.get("report_task_report"), item.get("work_type"), item.get("task_type"),
            item.get("phase"), item.get("network_object_type"),
        )
        item["task_report"] = task_report
        item["is_base"] = bool(task_report and task_report in base_works)
        item["price"] = float(prices.get(task_report, 0.0)) if task_report else 0.0
        item["customer"] = str(item.get("customer") or "РЛЭ").strip() or "РЛЭ"
        item["customer_key"] = _customer_key(item["customer"])
        item["org"] = (
            (user or {}).get("dept") or item.get("department") or "(без отделения)"
        )
        item["locale"] = (user or {}).get("locale") or "(без локали)"
        item["executor"] = (
            (user or {}).get("full_name") or item.get("assignee") or None
        )
        item["reestr_ok"] = _reestr_ok(item.get("reestr_number"))
        item["done_day"] = (
            item.get("done_day") or (str(item.get("submitted_at") or "")[:10] or None)
        )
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
    first_report = reports[0] if reports else (done_months[0].replace("-", " ") if done_months else None)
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
        has_rows = any(
            str(r.get("done_day") or "")[:7] == value for r in rows
        )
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


def supplement_candidates(rows: list[dict[str, Any]], period: str, customer: str = "") -> list[dict[str, Any]]:
    end = _period_end(period)
    cust = customer.strip()
    return [
        r for r in rows
        if not (r.get("report") or "").strip()
        and r.get("done_day") and str(r["done_day"]) <= end
        and r["reestr_ok"]
        and (not cust or r["customer"] == cust)
    ]


async def add_tasks_to_period(sand_session, period: str) -> dict[str, Any]:
    await ensure_mytrago_fin_schema(sand_session)
    fmt = _period_fmt(period)
    end = _period_end(period)
    sub = ("(SELECT r.done_day FROM rks_mobile_reports r WHERE r.task_number = owntask.task_number "
           "ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1)")
    result = await sand_session.execute(text(
        "UPDATE owntask SET report = :period "
        "WHERE status IN ('Выполнено', 'Отправлено') "
        "AND reestr_number IS NOT NULL AND TRIM(reestr_number) <> '' AND reestr_number <> 'Отклонён' "
        "AND (report IS NULL OR TRIM(report) = '') "
        f"AND {sub} IS NOT NULL AND {sub} <= :period_end"),
        {"period": fmt, "period_end": end})
    await sand_session.commit()
    return {"success": True, "period": fmt, "updated": result.rowcount}


async def supplement_period(sand_session, period: str, customer: str = "") -> dict[str, Any]:
    await ensure_mytrago_fin_schema(sand_session)
    fmt = _period_fmt(period)
    end = _period_end(period)
    sub = ("(SELECT r.done_day FROM rks_mobile_reports r WHERE r.task_number = owntask.task_number "
           "ORDER BY r.submitted_at DESC, r.rowid DESC LIMIT 1)")
    where = (
        "status IN ('Выполнено', 'Отправлено') "
        "AND reestr_number IS NOT NULL AND TRIM(reestr_number) <> '' AND reestr_number <> 'Отклонён' "
        "AND (report IS NULL OR TRIM(report) = '') "
        f"AND {sub} IS NOT NULL AND {sub} <= :period_end"
    )
    params: dict[str, Any] = {"period": fmt, "period_end": end}
    if customer.strip():
        where += " AND customer = :customer"
        params["customer"] = customer.strip()
    rows = (await sand_session.execute(text(
        f"SELECT task_number FROM owntask WHERE {where}"), params)).all()
    task_numbers = [r[0] for r in rows]
    result = await sand_session.execute(text(
        f"UPDATE owntask SET report = :period WHERE {where}"),
        {**params, "period": fmt})
    await sand_session.commit()
    return {"success": True, "updated": result.rowcount, "task_numbers": task_numbers}


async def rollback_period(sand_session, period: str) -> dict[str, Any]:
    await ensure_mytrago_fin_schema(sand_session)
    result = await sand_session.execute(text(
        "UPDATE owntask SET report = NULL WHERE report = :period"),
        {"period": _period_fmt(period)})
    await sand_session.commit()
    return {"success": True, "updated": result.rowcount}


async def discrepancies_update(
    sand_session, task_numbers: list[str], batch_id: str | None = None,
) -> dict[str, Any]:
    await ensure_mytrago_fin_schema(sand_session)
    batch = batch_id or uuid.uuid4().hex
    unique = list(dict.fromkeys(str(t).strip() for t in task_numbers if str(t).strip()))
    snapshot: dict[str, dict[str, Any]] = {}
    not_found = 0
    for tn in unique:
        row = (await sand_session.execute(text(
            "SELECT o.report, o.reestr_number, o.reestr_date, "
            "r.rowid AS report_rowid, r.task_report AS report_task_report "
            "FROM owntask o LEFT JOIN rks_mobile_reports r ON r.rowid = ("
            "SELECT r2.rowid FROM rks_mobile_reports r2 WHERE r2.task_number = o.task_number "
            "ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1) "
            "WHERE o.task_number = :tn"), {"tn": tn})).mappings().first()
        if row is None:
            not_found += 1
            continue
        snapshot[tn] = {
            "report": row["report"], "reestr_number": row["reestr_number"],
            "reestr_date": row["reestr_date"], "report_rowid": row["report_rowid"],
            "report_task_report": row["report_task_report"],
        }
        await sand_session.execute(text(
            "UPDATE owntask SET report = NULL, reestr_number = 'Отклонён', reestr_date = NULL "
            "WHERE task_number = :tn"), {"tn": tn})
        if row["report_rowid"] is not None:
            await sand_session.execute(text(
                "UPDATE rks_mobile_reports SET task_report = NULL WHERE rowid = :rowid"),
                {"rowid": row["report_rowid"]})
    if snapshot:
        await sand_session.execute(text(
            "INSERT INTO mytrago_discrepancies_log (batch_id, payload, created_at) "
            "VALUES (:batch_id, :payload, :created_at)"),
            {"batch_id": batch, "payload": json.dumps(snapshot, ensure_ascii=False),
             "created_at": datetime.now().isoformat(timespec="seconds")})
    await sand_session.commit()
    return {"success": True, "updated": len(snapshot), "not_found": not_found, "batch_id": batch}


async def discrepancies_rollback(sand_session, batch_id: str | None = None) -> dict[str, Any]:
    await ensure_mytrago_fin_schema(sand_session)
    if batch_id:
        row = (await sand_session.execute(text(
            "SELECT id, payload FROM mytrago_discrepancies_log WHERE batch_id = :batch_id "
            "ORDER BY id DESC LIMIT 1"), {"batch_id": batch_id})).mappings().first()
    else:
        row = (await sand_session.execute(text(
            "SELECT id, payload FROM mytrago_discrepancies_log ORDER BY id DESC LIMIT 1"))).mappings().first()
    if row is None:
        raise LookupError("Нет снимка для отката")
    snapshot = json.loads(row["payload"])
    restored = 0
    for tn, prev in snapshot.items():
        await sand_session.execute(text(
            "UPDATE owntask SET report = :report, reestr_number = :reestr_number, "
            "reestr_date = :reestr_date WHERE task_number = :tn"),
            {"tn": tn, "report": prev.get("report"), "reestr_number": prev.get("reestr_number"),
             "reestr_date": prev.get("reestr_date")})
        if prev.get("report_rowid") is not None:
            await sand_session.execute(text(
                "UPDATE rks_mobile_reports SET task_report = :task_report WHERE rowid = :rowid"),
                {"task_report": prev.get("report_task_report"), "rowid": prev.get("report_rowid")})
        restored += 1
    await sand_session.execute(text(
        "DELETE FROM mytrago_discrepancies_log WHERE id = :id"), {"id": row["id"]})
    await sand_session.commit()
    return {"success": True, "restored": restored}


async def discrepancies_discard(sand_session, batch_id: str | None) -> None:
    await ensure_mytrago_fin_schema(sand_session)
    if not batch_id:
        raise ValueError("Нет batch_id")
    await sand_session.execute(text(
        "DELETE FROM mytrago_discrepancies_log WHERE batch_id = :batch_id"), {"batch_id": batch_id})
    await sand_session.commit()
