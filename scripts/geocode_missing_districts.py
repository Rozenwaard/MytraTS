"""Re-geocode tasks with empty district/settlement via Nominatim.

For each such task: extract settlement from address, query Nominatim, validate
region (СПб/ЛО), then set department by settlement/town mapping (SETTLEMENT_DEPT).
Run: python scripts/geocode_missing_districts.py [--limit N]
"""
import json
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.assign_departments_by_district import (  # noqa: E402
    SETTLEMENT_DEPT, SPB_DISTRICT_DEPT, DISTRICT_DEPT, FULL_DEPT,
)

DB = ROOT / 'sand.db'
UA = {'User-Agent': 'MytraTS/1.0 (department assignment)'}
PREFIXES = ('пос.', 'п.', 'г.', 'гор.', 'д.', 'с.', 'сп.', 'гп.', 'снт.', 'тер.', 'массив.', 'уч-к.', 'д..')


def settlement_from_address(addr: str) -> str:
    for p in (addr or '').split(','):
        p = p.strip()
        low = p.lower()
        if any(low.startswith(pref) for pref in PREFIXES):
            if 'санкт-петербург' in low or 'ленинградская' in low:
                continue
            name = p.split('.', 1)[-1].strip() if '.' in p else p
            return name
    return ''


def nominatim(name: str, region: str) -> dict | None:
    query = f'{name}, {region}'
    url = 'https://nominatim.openstreetmap.org/search?' + urllib.parse.urlencode(
        {'q': query, 'format': 'jsonv2', 'addressdetails': 1, 'limit': 1})
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.load(r)
    except Exception:
        return None
    return data[0] if data else None


def dept_for(name: str, address: dict) -> str | None:
    for key, dept in SETTLEMENT_DEPT.items():
        if key in name.lower():
            return dept
    for field in ('town', 'city', 'suburb', 'city_district'):
        val = (address.get(field) or '').lower()
        for key, dept in SETTLEMENT_DEPT.items():
            if key in val:
                return dept
    return None


def main() -> None:
    limit = None
    if '--limit' in sys.argv:
        limit = int(sys.argv[sys.argv.index('--limit') + 1])
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT task_number, address FROM owntask "
        "WHERE (settlement IS NULL OR TRIM(settlement)='') "
        "AND (district IS NULL OR TRIM(district)='') "
        "AND (zone_source IS NULL OR zone_source='geometry')").fetchall()
    if limit:
        rows = rows[:limit]
    print('to geocode:', len(rows))
    done = changed = skipped = 0
    for r in rows:
        name = settlement_from_address(r['address'])
        if not name:
            skipped += 1
            continue
        is_spb = 'санкт-петербург' in (r['address'] or '').lower() or 'спб' in (r['address'] or '').lower()
        region = 'Санкт-Петербург' if is_spb else 'Ленинградская область'
        d = nominatim(name, region)
        time.sleep(1.1)
        if not d:
            skipped += 1
            continue
        addr = d.get('address') or {}
        state = (addr.get('state') or '').lower()
        if region.lower() not in state and not state.startswith(region.lower()[:8]):
            skipped += 1
            continue
        dept = dept_for(name, addr) or dept_for(r['address'] or '', addr)
        if not dept:
            skipped += 1
            continue
        short = dept
        full = FULL_DEPT.get(short)
        if not full:
            skipped += 1
            continue
        con.execute(
            "UPDATE owntask SET lat=?, lng=?, department=?, zone_dept=?, zone_source='nominatim' "
            "WHERE task_number=?",
            (float(d['lat']), float(d['lon']), full, short, r['task_number']))
        changed += 1
        done += 1
        if done % 20 == 0:
            con.commit()
            print('  ...', done, 'updated')
    con.commit()
    print('updated:', changed, '| skipped:', skipped)
    for row in con.execute("SELECT department, COUNT(*) n FROM owntask GROUP BY department ORDER BY n DESC"):
        print('  ', row[0], row[1])
    con.close()


if __name__ == '__main__':
    main()
