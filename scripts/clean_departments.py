"""Remove non-canonical department names from inbound/owntask.

Only 13 operating departments are allowed. BFL source names are mapped:
- by linked inbound.department_our first;
- by zone_dept next;
- by a small alias table for legacy rows without zone.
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
CANON = set(FULL_DEPT.values())

ALIASES = {
    'приозерское': 'Приозерское отделение',
    'рощинское': 'Выборгское отделение',
    'выборгское': 'Выборгское отделение',
    'кингисеппское': 'Кингисеппское отделение',
    'тосненское': 'Тосненское отделение',
    'гатчинское': 'Гатчинское отделение',
    'пушкинское': 'Пушкинское отделение',
    'лужское': 'Лужское отделение',
    'лодейнопольское': 'Новоладожское отделение',
    'кировское': 'Тосненское отделение',
    'новоладожское': 'Новоладожское отделение',
    'курортное': 'Курортное отделение',
    'всеволожское': 'Всеволожское отделение',
    'петродворцовое': 'Петродворцовое отделение',
    'сертоловское': 'Сертоловское отделение',
    'тихвинское': 'Тихвинское отделение',
}


def connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=30000')
    return con


def root_name(value: str) -> str:
    s = (value or '').strip().lower().replace('ё', 'е')
    for suffix in (' отделение', ' осэ для бфл', ' осэ'):
        s = s.replace(suffix, '')
    return s.split()[0] if s else ''


def main() -> None:
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    for db in (INBOUND, SAND):
        if db.exists():
            backup = db.with_name(f'{db.stem}_before_dept_clean_{stamp}.db')
            shutil.copy2(db, backup)
            print('backup:', backup)

    inbound = connect(INBOUND)
    sand = connect(SAND)
    by_uid = {r['task_uid']: r['department_our'] for r in inbound.execute(
        "SELECT task_uid, department_our FROM incoming_tasks WHERE department_our IS NOT NULL"
    )}

    changed_in = 0
    for r in inbound.execute("SELECT task_uid, department, department_our, zone_dept FROM incoming_tasks").fetchall():
        current = (r['department_our'] or r['department'] or '').strip()
        target = current if current in CANON else None
        if not target:
            target = FULL_DEPT.get((r['zone_dept'] or '').strip())
        if not target:
            target = ALIASES.get(root_name(r['department'] or ''))
        if target and (r['department'] != target or r['department_our'] != target):
            inbound.execute(
                "UPDATE incoming_tasks SET department=?, department_our=? WHERE task_uid=?",
                (target, target, r['task_uid']),
            )
            changed_in += 1
        elif not target:
            inbound.execute(
                "UPDATE incoming_tasks SET department=NULL, department_our=NULL WHERE task_uid=?",
                (r['task_uid'],),
            )
            changed_in += 1
    inbound.commit()

    changed_sand = 0
    for r in sand.execute("SELECT task_number, task_uid, department, zone_dept FROM owntask").fetchall():
        current = (r['department'] or '').strip()
        if current in CANON:
            continue
        target = by_uid.get(r['task_uid'])
        if not target:
            target = FULL_DEPT.get((r['zone_dept'] or '').strip())
        if not target:
            target = ALIASES.get(root_name(current))
        sand.execute("UPDATE owntask SET department=? WHERE task_number=?", (target, r['task_number']))
        changed_sand += 1
    sand.commit()

    print('inbound changed:', changed_in)
    print('sand changed:', changed_sand)
    print('inbound non-canonical:', inbound.execute(
        "SELECT COUNT(*) FROM incoming_tasks WHERE department NOT IN "
        f"({','.join('?' for _ in CANON)})", tuple(CANON)
    ).fetchone()[0])
    print('sand non-canonical:', sand.execute(
        "SELECT COUNT(*) FROM owntask WHERE department IS NOT NULL AND department NOT IN "
        f"({','.join('?' for _ in CANON)})", tuple(CANON)
    ).fetchone()[0])
    print('sand departments:')
    for row in sand.execute(
        "SELECT COALESCE(NULLIF(department, ''), '—') d, COUNT(*) n FROM owntask GROUP BY d ORDER BY n DESC"
    ):
        print(' ', row['d'], row['n'])
    inbound.close()
    sand.close()


if __name__ == '__main__':
    main()
