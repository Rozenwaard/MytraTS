"""Нормализация адресов в inbound: убрать ведущий индекс и регион.

Регион хранится отдельно (колонка region), поэтому из address убираем
«188340 Ленинградская обл.» / «обл. Ленинградская» / «г. Санкт-Петербург»
в начале. Остаётся: «Гатчинский р-н, д. …», «пос. …», «ул. …».

Правила: docs/АДРЕСА-И-РАЙОНЫ.md.

Run: python scripts/normalize_inbound_addresses.py [--dry]
"""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.addresses import shorten_address  # noqa: E402

DB = ROOT / 'inbound.db'


def main() -> None:
    dry = '--dry' in sys.argv
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT task_uid, address FROM incoming_tasks "
        "WHERE address IS NOT NULL AND TRIM(address) <> ''").fetchall()
    changed = 0
    for r in rows:
        new = shorten_address(r['address'])
        if new != r['address']:
            changed += 1
            if not dry:
                con.execute("UPDATE incoming_tasks SET address=? WHERE task_uid=?",
                            (new, r['task_uid']))
    if not dry:
        con.commit()
    print('rows:', len(rows), '| changed:', changed, '| dry:', dry)
    for r in con.execute("SELECT address FROM incoming_tasks WHERE selected=1 LIMIT 5"):
        print('  ', r['address'])
    con.close()


if __name__ == '__main__':
    main()
