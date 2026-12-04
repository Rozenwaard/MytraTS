"""Backfill departments by geometry, not by source names.

Rule: task belongs to the department whose boundary contains the task
coordinate (H3 res9 cells built from OSM department polygons), not to the
department name coming from the source file.

Run:
    python scripts/backfill_departments.py
"""
import os
import shutil
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import h3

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


def cell_departments(con: sqlite3.Connection) -> dict[str, str]:
    """H3 res9 -> short department from zone_h3 (geometry boundaries)."""
    return {r['h3_res9']: r['dept'] for r in con.execute('SELECT h3_res9, dept FROM zone_h3')}


def full_dept(short: str | None) -> str | None:
    return FULL_DEPT.get(short or '')


def assign(con: sqlite3.Connection, table: str, cells: dict[str, str], inbound: bool) -> Counter:
    """Assign department/zone by point geometry; return counters."""
    counters: Counter = Counter()
    where = 'WHERE selected=1' if inbound else ''
    rows = con.execute(
        f'SELECT task_number, lat, lng FROM {table} {where}'
    ).fetchall() if not inbound else con.execute(
        'SELECT task_uid AS task_number, lat, lng FROM incoming_tasks WHERE selected=1'
    ).fetchall()

    for row in rows:
        lat, lng = row['lat'], row['lng']
        short = None
        if lat is not None and lng is not None:
            try:
                short = cells.get(h3.latlng_to_cell(float(lat), float(lng), 9))
            except (TypeError, ValueError):
                short = None
        dept = full_dept(short)
        if not dept:
            counters['unresolved'] += 1
            if inbound:
                con.execute(
                    "UPDATE incoming_tasks SET zone_dept=NULL, zone_source='no_geometry', "
                    "department_our=NULL, department=NULL WHERE task_uid=?",
                    (row['task_number'],),
                )
            else:
                con.execute(
                    "UPDATE owntask SET zone_dept=NULL, zone_source='no_geometry', department=NULL "
                    "WHERE task_number=?",
                    (row['task_number'],),
                )
            continue
        counters['resolved'] += 1
        if inbound:
            con.execute(
                "UPDATE incoming_tasks SET zone_dept=?, zone_source='geometry', "
                "department_our=?, department=? WHERE task_uid=?",
                (short, dept, dept, row['task_number']),
            )
        else:
            con.execute(
                "UPDATE owntask SET zone_dept=?, department=?, zone_source='geometry' "
                "WHERE task_number=?",
                (short, dept, row['task_number']),
            )
    con.commit()
    return counters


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
    for col in ('zone_dept', 'zone_source'):
        if col not in {r[1] for r in inbound.execute('PRAGMA table_info(incoming_tasks)')}:
            inbound.execute(f'ALTER TABLE incoming_tasks ADD COLUMN {col} TEXT')

    cells = cell_departments(inbound)
    print('zone_h3 cells:', len(cells))

    print('inbound:', dict(assign(inbound, 'incoming_tasks', cells, True)))
    print('sand:', dict(assign(sand, 'owntask', cells, False)))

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
