"""Скачивание старого финотчёта Алькора в общем формате."""
from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import text

from services.fin_report_mytrago import (
    _period_end,
    _period_fmt,
    _subject_for,
    alkor_report_filename,
    build_alkor_format_xlsx,
)

COMPLETED_STATUSES = ("Завершено", "Закрыто")


async def download_alkor_period(db_session, period: str) -> dict[str, Any]:
    """Добавляет завершённые строки с реестром в период и отдаёт xlsx."""
    fmt = _period_fmt(period)
    end = _period_end(period)
    result = await db_session.execute(text(
        "UPDATE main_afl SET report = :period "
        "WHERE status IN ('Завершено', 'Закрыто') "
        "AND reestr_number IS NOT NULL AND TRIM(reestr_number) <> '' "
        "AND reestr_number <> 'Отклонён' "
        "AND (report IS NULL OR TRIM(report) = '') "
        "AND done_day IS NOT NULL AND done_day <= :period_end"),
        {"period": fmt, "period_end": end})
    added = result.rowcount or 0
    await db_session.commit()

    rows = (await db_session.execute(text(
        "SELECT task_number, personal_account, customer, task_report, region, grid, "
        "reestr_number, reestr_date FROM main_afl "
        "WHERE report = :period AND reestr_number IS NOT NULL "
        "AND TRIM(reestr_number) <> '' AND reestr_number <> 'Отклонён' "
        "ORDER BY task_number"), {"period": fmt})).mappings().all()
    report_rows = []
    for row in rows:
        item = dict(row)
        item["source_label"] = "Алькор"
        item["eo_number"] = item.get("personal_account") or ""
        item["subject"] = _subject_for(item)
        item["branch"] = str(item.get("grid") or "").strip() or "-"
        report_rows.append(item)
    if not report_rows:
        raise ValueError("Нет завершённых заданий с реестром для отчёта за период")
    data = await asyncio.to_thread(build_alkor_format_xlsx, report_rows)
    return {
        "data": data,
        "filename": alkor_report_filename(period, "Алькор"),
        "added": added,
        "rows": len(report_rows),
    }
