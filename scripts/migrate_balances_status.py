"""Добавляет статус Балансам и заполняет его по наличию реестра.

Запуск:
    sudo -u mytra python3 /opt/mytra/scripts/migrate_balances_status.py /opt/mytra/mytra.db

Логика: есть корректный реестр → «Отправлено», иначе → «Выполнено».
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
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "mobnuis" not in tables:
        raise SystemExit("В базе нет таблицы mobnuis")
    cols = {r[1] for r in con.execute("PRAGMA table_info('mobnuis')")}
    if "status" not in cols:
        con.execute("ALTER TABLE mobnuis ADD COLUMN status TEXT")
        print("mobnuis.status: добавлена")
    con.execute(
        "UPDATE mobnuis SET status = CASE "
        "WHEN TRIM(COALESCE(reestr_number, '')) <> '' "
        "AND TRIM(reestr_number) <> 'Отклонён' THEN 'Отправлено' "
        "ELSE 'Выполнено' END"
    )
    con.commit()
    con.close()
    print(f"Статусы Балансов обновлены: {target_path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Укажите путь к mytra.db")
    migrate(Path(sys.argv[1]))
