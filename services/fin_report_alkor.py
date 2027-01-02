"""Скачивание объединённого финотчёта: Алькор + MytraGo + РКС + Балансы."""
from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import text

from services.fin_report_mytrago import (
    _period_end,
    _period_fmt,
    _subject_for,
    add_tasks_to_period,
    build_alkor_format_xlsx,
    fetch_mytrago_rows,
    unified_report_filename,
)

COMPLETED_STATUSES = ("Завершено", "Закрыто")


async def _alkor_report_rows(db_session, fmt: str) -> list[dict[str, Any]]:
    rows = (await db_session.execute(text(
        "SELECT task_number, personal_account, "
        "COALESCE(NULLIF(TRIM(meter_type), ''), "
        "NULLIF(TRIM(meter_type_1), ''), "
        "NULLIF(TRIM(meter_type_2), '')) AS meter_type, "
        "COALESCE(NULLIF(TRIM(meter_serial_number), ''), "
        "NULLIF(TRIM(meter_serial_number_1), ''), "
        "NULLIF(TRIM(meter_serial_number_2), '')) AS meter_number, "
        "customer, task_report, region, grid, "
        "reestr_number, reestr_date FROM main_afl "
        "WHERE report = :period AND reestr_number IS NOT NULL "
        "AND TRIM(reestr_number) <> '' AND reestr_number <> 'Отклонён' "
        "AND (duplicate_of IS NULL OR TRIM(duplicate_of) = '') "
        "ORDER BY task_number"), {"period": fmt})).mappings().all()
    result = []
    for row in rows:
        item = dict(row)
        item["source_label"] = "Алькор"
        item["eo_number"] = item.get("personal_account") or ""
        item["meter_type"] = item.get("meter_type") or ""
        item["meter_number"] = item.get("meter_number") or ""
        item["subject"] = _subject_for(item)
        item["branch"] = str(item.get("grid") or "").strip() or "-"
        result.append(item)
    return result


async def download_alkor_period(sand_session, db_session, period: str) -> dict[str, Any]:
    """Добавляет весь период по всем четырём источникам и отдаёт общий xlsx."""
    fmt = _period_fmt(period)
    end = _period_end(period)
    result = await db_session.execute(text(
        "UPDATE main_afl SET report = :period "
        "WHERE (duplicate_of IS NULL OR TRIM(duplicate_of) = '') "
        "AND status IN ('Завершено', 'Закрыто') "
        "AND reestr_number IS NOT NULL AND TRIM(reestr_number) <> '' "
        "AND reestr_number <> 'Отклонён' "
        "AND (report IS NULL OR TRIM(report) = '') "
        "AND done_day IS NOT NULL AND done_day <= :period_end"),
        {"period": fmt, "period_end": end})
    added_alkor = result.rowcount or 0
    await db_session.commit()
    new_result = await add_tasks_to_period(sand_session, db_session, period)

    rows = await _alkor_report_rows(db_session, fmt)
    new_rows = await fetch_mytrago_rows(sand_session, db_session)
    rows.extend(
        row for row in new_rows
        if _period_fmt(row.get("report") or "") == fmt and row.get("reestr_ok")
    )
    if not rows:
        raise ValueError("Нет завершённых заданий с реестром для отчёта за период")
    data = await asyncio.to_thread(build_alkor_format_xlsx, rows)
    return {
        "data": data,
        "filename": unified_report_filename(period),
        "added": added_alkor + int(new_result.get("updated") or 0),
        "rows": len(rows),
    }
