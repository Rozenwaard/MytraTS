"""Нормализация адресов в inbound: убрать ведущий индекс и регион.

Регион хранится отдельно (колонка region), поэтому из address убираем
«188340 Ленинградская обл.» / «обл. Ленинградская» / «г. Санкт-Петербург»
в начале. Остаётся: «Гатчинский р-н, д. …», «пос. …», «ул. …».

Run: python scripts/normalize_inbound_addresses.py [--dry]
"""
import re
import sqlite3
import sys
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / 'inbound.db'

INDEX_RE = re.compile(r'^\s*\d{6}\b\s*,?\s*')
REGION_RE = re.compile(
    r'^(?:Ленинградская\s+(?:обл\.?|область)|обл\.?\s*Ленинградская'
    r'|г\.?\s*Санкт-Петербург|Санкт-Петербург|СПб|ЛО)\s*$',
    re.IGNORECASE,
)


def normalize(addr: str | None) -> str:
    if not addr:
        return addr or ''
    parts = [p.strip() for p in addr.split(',')]
    if parts:
        parts[0] = INDEX_RE.sub('', parts[0]).strip()
    while parts and (not parts[0] or REGION_RE.match(parts[0])):
        parts.pop(0)
    return ', '.join(p for p in parts if p)


def main() -> None:
    dry = '--dry' in sys.argv
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT task_uid, address FROM incoming_tasks "
        "WHERE address IS NOT NULL AND TRIM(address) <> ''").fetchall()
    changed = 0
    for r in rows:
        new = normalize(r['address'])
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
