"""Переносит мобильные миграции на целевую sand.db (например, прод).

Запуск на сервере/машине с доступом к целевой БД:
    python scripts/migrate_mobile_for_prod.py "C:\\path\\to\\prod\\sand.db"

Справочники берутся из scripts/mobile_dict_seed.json, исходная sand.db не нужна.
Скрипт идемпотентный.
"""
import json
import sqlite3
import sys
from pathlib import Path

SEED = Path(__file__).with_name('mobile_dict_seed.json')
COLUMNS = {
    'owntask': {
        'meter_high': 'TEXT',
        'scenario_failed': 'TEXT',
        'scenario_fail_reason': 'TEXT',
        'report': 'TEXT',
    },
    'rks_task': {
        'report': 'TEXT',
    },
    'rks_mobile_reports': {
        'tariff_count': 'INTEGER',
        'meter_branch': 'TEXT',
        'meter_serial_number': 'TEXT',
        'meter_admission_result': 'TEXT',
        'meter_rejection_reason': 'TEXT',
        'seals_json': 'TEXT',
        'meter_installation_zone': 'TEXT',
        'readings_impossible': 'TEXT',
        'meter_high': 'TEXT',
        'instrumental_conclusion': 'TEXT',
        'instrumental_violation': 'TEXT',
        'instrumental_violation_type': 'TEXT',
        'instrumental_phase': 'TEXT',
        'instrumental_coefficient': 'TEXT',
        'final_photos': 'TEXT',
        'mpi': 'TEXT',
        'norm': 'INTEGER',
        'bypass': 'TEXT',
        'no_damage': 'TEXT',
        'seals_ok': 'TEXT',
        'no_access': 'TEXT',
        'high_pu': 'TEXT',
        'vpu_no_remote': 'TEXT',
        'damage_reasons': 'TEXT',
        'seal_reasons': 'TEXT',
        'restore_account': 'TEXT',
        'mpi_expired': 'TEXT',
        'binding_incorrect': 'TEXT',
        'meter_absent': 'TEXT',
        'scenario_fail_reason': 'TEXT',
    },
}

if len(sys.argv) < 2:
    raise SystemExit('Укажите путь к целевой sand.db')

target_path = Path(sys.argv[1])
if not target_path.exists():
    raise SystemExit(f'Нет файла: {target_path}')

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

rows = json.loads(SEED.read_text(encoding='utf-8'))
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
    "SELECT kind, COUNT(*) FROM rks_dict GROUP BY kind ORDER BY kind"
):
    print(f'  {kind}: {n}')
dst.close()
