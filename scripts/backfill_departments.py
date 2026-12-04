"""Backfill canonical departments in inbound and sand.

Source departments are BFL OSЭ names ("Лодейнопольское ОСЭ для БФЛ"),
but our operating departments are determined by zone_dept
("Новая Ладога" -> "Новоладожское отделение").

Run:
    python scripts/backfill_departments.py
"""
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from services.inbound import FULL_DEPT  # noqa: E402

INBOUND = Path(os.environ.get('INBOUND_DB', ROOT / 'inbound.db'))
SAND = Path(os.environ.get('SAND_DB', ROOT / 'sand.db'))


def connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=30000')
    return con


def main() -> None:
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    for db in (INBOUND, SAND):
        if db.exists():
            backup = db.with_name(f'{db.stem}_before_dept_backfill_{stamp}.db')
            shutil.copy2(db, backup)
            print('backup:', backup)

    inbound = connect(INBOUND)
    sand = connect(SAND)

    cols = {r[1] for r in inbound.execute('PRAGMA table_info(incoming_tasks)')}
    if 'department_our' not in cols:
        inbound.execute('ALTER TABLE incoming_tasks ADD COLUMN department_our TEXT')

    changed_in = 0
    for short, full in FULL_DEPT.items():
        cur = inbound.execute(
            "UPDATE incoming_tasks SET department_our=?, department=? "
            "WHERE selected=1 AND zone_dept=? AND (department_our IS NULL OR department_our<>? OR department<>?)",
            (full, full, short, full, full),
        )
        changed_in += cur.rowcount
    inbound.commit()

    changed_sand = 0
    for short, full in FULL_DEPT.items():
        cur = sand.execute(
            "UPDATE owntask SET department=? "
            "WHERE zone_dept=? AND (department IS NULL OR department<>?)",
            (full, short, full),
        )
        changed_sand += cur.rowcount

    # Старые строки без zone_dept (O26 и тестовые клоны) — по источнику.
    source_map = {
        'Новоладожское ОСЭ для БФЛ': 'Новоладожское отделение',
        'Лодейнопольское ОСЭ для БФЛ': 'Новоладожское отделение',
        'Кировское ОСЭ для БФЛ': 'Тосненское отделение',
    }
    for old, full in source_map.items():
        cur = sand.execute("UPDATE owntask SET department=? WHERE department=?", (full, old))
        changed_sand += cur.rowcount
    sand.commit()

    print('inbound changed:', changed_in)
    print('sand changed:', changed_sand)
    print('inbound by department_our:')
    for row in inbound.execute(
        "SELECT COALESCE(NULLIF(department_our, ''), '—') d, COUNT(*) n "
        "FROM incoming_tasks WHERE selected=1 GROUP BY d ORDER BY n DESC"
    ):
        print(f'  {row["d"]}: {row["n"]}')
    print('sand by department:')
    for row in sand.execute(
        "SELECT COALESCE(NULLIF(department, ''), '—') d, COUNT(*) n "
        "FROM owntask GROUP BY d ORDER BY n DESC"
    ):
        print(f'  {row["d"]}: {row["n"]}')

    inbound.close()
    sand.close()


if __name__ == '__main__':
    main()
