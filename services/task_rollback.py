"""Откат выполненного/отправленного задания в «Создано» с удалением отчёта."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from services.rks import PHOTOS_DIR

ROLLBACK_ALLOWED_STATUSES = ("Выполнено", "Отправлено")
ROLLBACK_TABLES = ("rks_task", "owntask")


async def rollback_completed_task(sand_session, table: str, task_number: str) -> dict:
    """Сбрасывает задание, удаляет его отчёт, фото и связанные назначения.

    Файлы удаляются только после успешного commit, чтобы при ошибке БД не
    оставить строки без изображений.
    """
    if table not in ROLLBACK_TABLES:
        raise ValueError("Неизвестный тип задания")
    task_number = (task_number or "").strip()
    if not task_number:
        raise ValueError("Не указан номер задания")

    task = (await sand_session.execute(
        text(f"SELECT status FROM {table} WHERE task_number = :tn"),
        {"tn": task_number},
    )).mappings().first()
    if task is None:
        raise LookupError("Задание не найдено")
    if (task["status"] or "") not in ROLLBACK_ALLOWED_STATUSES:
        raise ValueError("Откатить можно только выполненное или отправленное задание")

    report_ids = [r[0] for r in (await sand_session.execute(
        text("SELECT client_op_id FROM rks_mobile_reports WHERE task_number = :tn"),
        {"tn": task_number},
    )).all()]
    photo_rows = (await sand_session.execute(
        text("SELECT id, path FROM rks_mobile_photos WHERE task_number = :tn"),
        {"tn": task_number},
    )).mappings().all()

    await sand_session.execute(
        text("DELETE FROM rks_mobile_photos WHERE task_number = :tn"),
        {"tn": task_number},
    )
    await sand_session.execute(
        text("DELETE FROM rks_mobile_reports WHERE task_number = :tn"),
        {"tn": task_number},
    )

    if table == "rks_task":
        await sand_session.execute(
            text("DELETE FROM rks_task_assignees WHERE task_number = :tn"),
            {"tn": task_number},
        )
        await sand_session.execute(text(
            "UPDATE rks_task SET status = 'Создано', assignee = NULL, co_executor = NULL, "
            "work_date = NULL, violations = NULL, reestr_number = NULL, reestr_date = NULL "
            "WHERE task_number = :tn"), {"tn": task_number})
    else:
        await sand_session.execute(
            text("DELETE FROM owntask_assignees WHERE task_number = :tn"),
            {"tn": task_number},
        )
        await sand_session.execute(text(
            "UPDATE owntask SET status = 'Создано', assignee = NULL, reestr_number = NULL, "
            "reestr_date = NULL, scenario_failed = NULL, scenario_fail_reason = NULL, "
            "updated_at = datetime('now') WHERE task_number = :tn"),
            {"tn": task_number})

    await sand_session.commit()

    base = Path(PHOTOS_DIR).resolve()
    deleted_files = 0
    for row in photo_rows:
        raw = (row["path"] or "").strip()
        if not raw:
            continue
        try:
            file_path = (base / raw).resolve()
            file_path.relative_to(base)
            if file_path.is_file():
                file_path.unlink()
                deleted_files += 1
        except (OSError, ValueError):
            continue

    return {
        "success": True,
        "status": "Создано",
        "reports_deleted": len(report_ids),
        "photos_deleted": len(photo_rows),
        "files_deleted": deleted_files,
    }


async def delete_rks_task(sand_session, task_number: str) -> dict:
    """Полностью удаляет РКС-задание (админское действие).

    Возвращает пути фото для удаления файлов после commit вызывающим кодом.
    """
    task_number = (task_number or "").strip()
    if not task_number:
        raise ValueError("Не указан номер задания")
    task = (await sand_session.execute(text(
        "SELECT id, point_id, upload_id, status FROM rks_task WHERE task_number = :tn"),
        {"tn": task_number})).mappings().first()
    if task is None:
        raise LookupError("Задание не найдено")

    report_ids = (await sand_session.execute(text(
        "SELECT client_op_id FROM rks_mobile_reports WHERE task_number = :tn"),
        {"tn": task_number})).scalars().all()
    photo_rows = (await sand_session.execute(text(
        "SELECT path FROM rks_mobile_photos WHERE task_number = :tn"),
        {"tn": task_number})).mappings().all()
    photo_paths = [r["path"] for r in photo_rows if r["path"]]

    await sand_session.execute(text(
        "DELETE FROM rks_mobile_photos WHERE task_number = :tn"), {"tn": task_number})
    await sand_session.execute(text(
        "DELETE FROM rks_mobile_reports WHERE task_number = :tn"), {"tn": task_number})
    await sand_session.execute(text(
        "DELETE FROM rks_task_assignees WHERE task_number = :tn"), {"tn": task_number})
    await sand_session.execute(text(
        "DELETE FROM rks_task WHERE task_number = :tn"), {"tn": task_number})

    point_id = task["point_id"]
    if point_id is not None:
        consumer_id = (await sand_session.execute(text(
            "SELECT consumer_id FROM rks_consumer_point WHERE id = :id"),
            {"id": point_id})).scalar()
        await sand_session.execute(text(
            "DELETE FROM rks_consumer_point WHERE id = :id AND NOT EXISTS "
            "(SELECT 1 FROM rks_task t WHERE t.point_id = rks_consumer_point.id)"),
            {"id": point_id})
        if consumer_id is not None:
            await sand_session.execute(text(
                "DELETE FROM rks_consumer WHERE id = :id AND NOT EXISTS "
                "(SELECT 1 FROM rks_consumer_point p WHERE p.consumer_id = rks_consumer.id)"),
                {"id": consumer_id})

    return {
        "success": True,
        "task_number": task_number,
        "status": task["status"],
        "upload_id": task["upload_id"],
        "reports_deleted": len(report_ids),
        "photos_deleted": len(photo_rows),
        "photo_paths": photo_paths,
    }
