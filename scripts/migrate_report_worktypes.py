"""Нормализует «Вид работ в отчёте» РКС/MytraGo в work_catalog.short.

Старые мобильные отчёты писали в rks_mobile_reports.task_report сырое поручение
(«Проверка», «Допуск ПУ», «Инструментальная проверка»). Скрипт пересчитывает его
по текущим work_type/task_type/phase задания. Идемпотентный.

Запуск:
    sudo -u mytra python3 /opt/mytra/scripts/migrate_report_worktypes.py /opt/mytra/sand.db
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from services.rks import normalize_report_work_type  # noqa: E402


def migrate(target_path: Path) -> None:
    if not target_path.exists():
        raise SystemExit(f"Нет файла: {target_path}")
    con = sqlite3.connect(target_path)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        """
        SELECT r.rowid, r.task_number, r.task_report, r.network_object_type,
               COALESCE(o.work_type, t.work_type) AS work_type,
               COALESCE(o.task_type, t.task_type) AS task_type,
               COALESCE(o.phase, p.phase) AS phase
        FROM rks_mobile_reports r
        LEFT JOIN owntask o ON o.task_number = r.task_number
        LEFT JOIN rks_task t ON t.task_number = r.task_number
        LEFT JOIN rks_consumer_point p ON p.id = t.point_id
        """
    ).fetchall()

    updated = 0
    for row in rows:
        normalized = normalize_report_work_type(
            row["task_report"], row["work_type"], row["task_type"],
            row["phase"], row["network_object_type"],
        )
        if normalized and normalized != row["task_report"]:
            con.execute(
                "UPDATE rks_mobile_reports SET task_report = ? WHERE rowid = ?",
                (normalized, row["rowid"]),
            )
            updated += 1
    con.commit()
    con.close()
    print(f"Нормализовано отчётов: {updated} из {len(rows)}")
    print(f"Готово: {target_path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Укажите путь к sand.db")
    migrate(Path(sys.argv[1]))
