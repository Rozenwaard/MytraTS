"""Помощники по исполнителям: кто фактически закрыл задание."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import text


async def resolve_device_user_names(sand_session, db_session, device_ids) -> dict[str, str]:
    """Вернуть device_id → ФИО текущего владельца устройства."""
    clean_ids = sorted({str(d) for d in device_ids if d})
    if not clean_ids:
        return {}
    names = ", ".join(f":d{i}" for i in range(len(clean_ids)))
    params = {f"d{i}": d for i, d in enumerate(clean_ids)}
    devices = (await sand_session.execute(text(
        f"SELECT device_id, user_id FROM rks_devices WHERE device_id IN ({names})"), params
    )).mappings().all()
    user_ids = sorted({d["user_id"] for d in devices if d["user_id"] is not None})
    if not user_ids:
        return {}
    user_names = ", ".join(f":u{i}" for i in range(len(user_ids)))
    user_params = {f"u{i}": uid for i, uid in enumerate(user_ids)}
    users = (await db_session.execute(text(
        f"SELECT id, full_name FROM users WHERE id IN ({user_names})"), user_params
    )).mappings().all()
    by_user_id = {u["id"]: u["full_name"] for u in users if u["full_name"]}
    return {
        d["device_id"]: by_user_id[d["user_id"]]
        for d in devices
        if d["user_id"] in by_user_id
    }


async def collapse_completed_assignees(
    sand_session,
    task_number: str,
    winner: str,
    source: str,
) -> None:
    """Оставить в задании только победителя гонки отчётов."""
    if not winner:
        return
    if source == "own":
        task_table = "owntask"
        assignee_table = "owntask_assignees"
    else:
        task_table = "rks_task"
        assignee_table = "rks_task_assignees"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    await sand_session.execute(text(
        f"UPDATE {task_table} SET assignee = :assignee WHERE task_number = :tn"),
        {"assignee": winner, "tn": task_number})
    await sand_session.execute(text(
        f"DELETE FROM {assignee_table} WHERE task_number = :tn AND assignee <> :assignee"),
        {"assignee": winner, "tn": task_number})
    await sand_session.execute(text(
        f"INSERT OR IGNORE INTO {assignee_table} (task_number, assignee, assigned_at) "
        "VALUES (:tn, :assignee, :ts)"),
        {"tn": task_number, "assignee": winner, "ts": now})
