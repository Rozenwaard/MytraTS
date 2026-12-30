"""Хранит коэффициент трансформации тока (Ктт) у точки учёта РКС.

Добавляет rks_consumer_point.transformation_coefficient и заполняет его из
последнего непустого значения rks_mobile_reports.instrumental_coefficient.
Скрипт идемпотентный, повторный запуск безопасен.

Запуск:
    sudo -u mytra python3 /opt/mytra/scripts/migrate_rks_transformation_coefficient.py /opt/mytra/sand.db
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path


def migrate(target_path: Path) -> None:
    if not target_path.exists():
        raise SystemExit(f"Нет файла: {target_path}")
    db = sqlite3.connect(target_path)
    cur = db.cursor()

    point_cols = {r[1] for r in cur.execute("PRAGMA table_info('rks_consumer_point')")}
    if not point_cols:
        raise SystemExit("В базе нет таблицы rks_consumer_point")
    if "transformation_coefficient" not in point_cols:
        cur.execute(
            "ALTER TABLE rks_consumer_point "
            "ADD COLUMN transformation_coefficient TEXT"
        )
        print("rks_consumer_point.transformation_coefficient: добавлена")

    cur.execute(
        """
        UPDATE rks_consumer_point
        SET transformation_coefficient = (
            SELECT r.instrumental_coefficient
            FROM rks_task t
            JOIN rks_mobile_reports r ON r.task_number = t.task_number
            WHERE t.point_id = rks_consumer_point.id
              AND TRIM(COALESCE(r.instrumental_coefficient, '')) <> ''
            ORDER BY r.submitted_at DESC, r.rowid DESC
            LIMIT 1
        )
        WHERE (transformation_coefficient IS NULL OR TRIM(transformation_coefficient) = '')
          AND EXISTS (
            SELECT 1
            FROM rks_task t
            JOIN rks_mobile_reports r ON r.task_number = t.task_number
            WHERE t.point_id = rks_consumer_point.id
              AND TRIM(COALESCE(r.instrumental_coefficient, '')) <> ''
          )
        """
    )
    filled = cur.rowcount
    db.commit()
    db.close()
    print(f"Заполнено коэффициентов: {filled}")
    print(f"Готово: {target_path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Укажите путь к sand.db")
    migrate(Path(sys.argv[1]))
