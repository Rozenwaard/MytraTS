"""Календарь согласованного времени проверки для РКС.

Слоты — часовые. На исполнителя в каждом часу можно поставить не более
двух активных заданий; двухчасовые задания занимают два часа.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable

from sqlalchemy import text

from services.rks import (
    STATUS_ASSIGNED,
    STATUS_CREATED,
    STATUS_IN_WORK,
    STATUS_MP,
)

SLOT_START_HOUR = 10
SLOT_END_HOUR = 18
SLOT_CAPACITY = 2
ACTIVE_STATUSES = (STATUS_CREATED, STATUS_ASSIGNED, STATUS_MP, STATUS_IN_WORK)


def slot_hours(work_type: str | None) -> int:
    """Проверка — час, инструментальная проверка/допуск — два часа."""
    low = (work_type or "").lower()
    if "инструменталь" in low or "допуск" in low:
        return 2
    return 1


def parse_planned_at(value: str | None) -> datetime:
    """Строгий разбор 'YYYY-MM-DD HH:MM' (шаг слота — час)."""
    raw = (value or "").strip()
    if not raw:
        raise ValueError("Не указано время")
    try:
        dt = datetime.strptime(raw, "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise ValueError("Время должно быть в формате ГГГГ-ММ-ДД ЧЧ:ММ") from exc
    if dt.minute != 0:
        raise ValueError("Шаг времени — один час")
    return dt


def planned_end(value: str | None, work_type: str | None) -> str | None:
    """Конец слота для вывода в интерфейсе; None, если времени нет/оно битое."""
    if not value:
        return None
    try:
        dt = parse_planned_at(value)
    except ValueError:
        return None
    return (dt + timedelta(hours=slot_hours(work_type))).strftime("%Y-%m-%d %H:%M")


def validate_slot(dt: datetime, work_type: str | None) -> None:
    hours = slot_hours(work_type)
    if dt.hour < SLOT_START_HOUR or dt.hour + hours > SLOT_END_HOUR:
        raise ValueError("Слот вне рабочего окна 10:00–18:00")


def slot_end_hour(start_hour: int, work_type: str | None) -> str:
    hours = slot_hours(work_type)
    return f"{start_hour + hours:02d}:00"


async def task_assignees(
    sand_session,
    task_number: str,
    fallback_assignee: str | None = None,
) -> list[str]:
    """Исполнители задания из rks_task_assignees; fallback — rks_task.assignee."""
    rows = (await sand_session.execute(text(
        "SELECT assignee FROM rks_task_assignees WHERE task_number = :tn ORDER BY id"),
        {"tn": task_number})).scalars().all()
    names = [str(n).strip() for n in rows if str(n or "").strip()]
    if not names and (fallback_assignee or "").strip():
        names = [str(fallback_assignee).strip()]
    # На всякий случай без дублей.
    return list(dict.fromkeys(names))


async def _busy_counts(
    sand_session,
    date_str: str,
    exclude_task_number: str | None = None,
) -> dict[str, dict[int, int]]:
    """{исполнитель: {час: число активных назначений}} на дату."""
    sql = (
        "SELECT task_number, planned_at, work_type, assignee "
        "FROM rks_task "
        "WHERE status IN (:s1, :s2, :s3, :s4) "
        "AND planned_at IS NOT NULL "
        "AND substr(planned_at, 1, 10) = :date"
    )
    params: dict = {
        "s1": ACTIVE_STATUSES[0], "s2": ACTIVE_STATUSES[1],
        "s3": ACTIVE_STATUSES[2], "s4": ACTIVE_STATUSES[3],
        "date": date_str,
    }
    if exclude_task_number:
        sql += " AND task_number <> :exclude"
        params["exclude"] = exclude_task_number
    rows = (await sand_session.execute(text(sql), params)).mappings().all()
    if not rows:
        return {}

    task_numbers = [r["task_number"] for r in rows]
    marks = ", ".join(f":tn{i}" for i in range(len(task_numbers)))
    assign_params = {f"tn{i}": tn for i, tn in enumerate(task_numbers)}
    assign_rows = (await sand_session.execute(text(
        f"SELECT task_number, assignee FROM rks_task_assignees WHERE task_number IN ({marks})"),
        assign_params)).mappings().all()
    by_task: dict[str, list[str]] = {}
    for r in assign_rows:
        name = str(r["assignee"] or "").strip()
        if name:
            by_task.setdefault(r["task_number"], []).append(name)

    counts: dict[str, dict[int, int]] = {}
    for r in rows:
        names = by_task.get(r["task_number"]) or (
            [str(r["assignee"]).strip()] if str(r["assignee"] or "").strip() else []
        )
        if not names:
            continue
        try:
            start = datetime.strptime(r["planned_at"], "%Y-%m-%d %H:%M")
        except (TypeError, ValueError):
            continue
        hours = slot_hours(r["work_type"])
        for hour in range(start.hour, start.hour + hours):
            for name in names:
                bucket = counts.setdefault(name, {})
                bucket[hour] = bucket.get(hour, 0) + 1
    return counts


async def available_slots(
    sand_session,
    *,
    date_str: str,
    work_type: str | None,
    assignees: Iterable[str],
    exclude_task_number: str | None = None,
) -> list[dict]:
    """Все старты на дату с признаком доступности для всех исполнителей."""
    names = list(dict.fromkeys(str(n).strip() for n in assignees if str(n or "").strip()))
    counts = await _busy_counts(sand_session, date_str, exclude_task_number)
    hours = slot_hours(work_type)
    slots: list[dict] = []
    for hour in range(SLOT_START_HOUR, SLOT_END_HOUR - hours + 1):
        available = bool(names)
        if available:
            for name in names:
                for h in range(hour, hour + hours):
                    if counts.get(name, {}).get(h, 0) + 1 > SLOT_CAPACITY:
                        available = False
                        break
                if not available:
                    break
        slots.append({
            "start": f"{hour:02d}:00",
            "end": slot_end_hour(hour, work_type),
            "available": available,
        })
    return slots


async def slot_available(
    sand_session,
    *,
    date_str: str,
    start_time: str,
    work_type: str | None,
    assignees: Iterable[str],
    exclude_task_number: str | None = None,
) -> bool:
    slots = await available_slots(
        sand_session,
        date_str=date_str,
        work_type=work_type,
        assignees=assignees,
        exclude_task_number=exclude_task_number,
    )
    return any(s["start"] == start_time and s["available"] for s in slots)
