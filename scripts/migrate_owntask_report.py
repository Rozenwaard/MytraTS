"""Добавляет owntask.report для финотчёта MytraGo и служебный журнал разногласий.

Запуск:
    sudo -u mytra python3 /opt/mytra/scripts/migrate_owntask_report.py /opt/mytra/sand.db

Скрипт идемпотентный.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path


def migrate(target_path: Path) -> None:
    if not target_path.exists():
        raise SystemExit(f"Нет файла: {target_path}")
    con = sqlite3.connect(target_path)
    cols = {r[1] for r in con.execute("PRAGMA table_info('owntask')")}
    if not cols:
        raise SystemExit("В базе нет таблицы owntask")
    if "report" not in cols:
        con.execute("ALTER TABLE owntask ADD COLUMN report TEXT")
        print("owntask.report: добавлена")
    con.execute(
        "CREATE TABLE IF NOT EXISTS mytrago_discrepancies_log ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT, payload TEXT, created_at TEXT)"
    )
    con.commit()
    con.close()
    print(f"Готово: {target_path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Укажите путь к sand.db")
    migrate(Path(sys.argv[1]))
