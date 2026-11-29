"""Переносит мобильные миграции с локальной sand.db на другую (например, прод).

Запуск:
    python scripts/migrate_mobile_for_prod.py "C:\\path\\to\\prod\\sand.db"
Скрипт идемпотентный: колонки добавляются при отсутствии, справочники обновляются.
"""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'sand.db'
KINDS = (
    'meter_ownership', 'seal_type', 'seal_place', 'meter_rejection_reason',
    'violation', 'violation_group', 'act_type', 'additional_work', 'return_reason',
)
COLUMNS = {
    'rks_mobile_reports': {
        'tariff_count': 'INTEGER',
        'meter_branch': 'TEXT',
        'meter_serial_number': 'TEXT',
        'meter_admission_result': 'TEXT',
        'meter_rejection_reason': 'TEXT',
        'seals_json': 'TEXT',
    },
}

if len(sys.argv) < 2:
    raise SystemExit('Укажите путь к целевой sand.db')

target_path = Path(sys.argv[1])
if not target_path.exists():
    raise SystemExit(f'Нет файла: {target_path}')

src = sqlite3.connect(f'file:{SOURCE}?mode=ro', uri=True)
dst = sqlite3.connect(target_path)
cur = dst.cursor()

for table, cols in COLUMNS.items():
    existing = {r[1] for r in cur.execute(f'PRAGMA table_info({table})')}
    for name, typ in cols.items():
        if name not in existing:
            cur.execute(f'ALTER TABLE {table} ADD COLUMN {name} {typ}')
            print(f'{table}.{name}: добавлена')

dict_cols = {r[1] for r in cur.execute('PRAGMA table_info(rks_dict)')}
if 'parent_code' not in dict_cols:
    cur.execute('ALTER TABLE rks_dict ADD COLUMN parent_code TEXT')
    print('rks_dict.parent_code: добавлена')

rows = src.execute(
    "SELECT kind, code, title, parent_code FROM rks_dict WHERE kind IN (%s)"
    % ','.join('?' for _ in KINDS),
    KINDS,
).fetchall()

added = updated = 0
for kind, code, title, parent in rows:
    found = cur.execute(
        "SELECT id FROM rks_dict WHERE kind=? AND code=?", (kind, code)
    ).fetchone()
    if found:
        cur.execute(
            "UPDATE rks_dict SET title=?, parent_code=? WHERE id=?",
            (title, parent, found[0]),
        )
        updated += 1
    else:
        cur.execute(
            "INSERT INTO rks_dict (kind, code, title, parent_code) VALUES (?, ?, ?, ?)",
            (kind, code, title, parent),
        )
        added += 1

dst.commit()
print(f'справочники: добавлено {added}, обновлено {updated}')
for kind, n in cur.execute(
    "SELECT kind, COUNT(*) FROM rks_dict WHERE kind IN (%s) GROUP BY kind ORDER BY kind"
    % ','.join('?' for _ in KINDS), KINDS
):
    print(f'  {kind}: {n}')
src.close()
dst.close()
