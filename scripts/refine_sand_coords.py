"""Refine owntask coordinates that do not fall inside a department boundary."""
import json
import re
import shutil
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import h3

ROOT = Path(r'C:\Users\ASUS\MaterialThought\MytraTS')
DB = ROOT / 'sand.db'
UA = 'MytraGo/0.1 (refine owntask coordinates; local)'


def clean(value: str) -> str:
    s = re.sub(r'р-н\.?', ' ', value or '', flags=re.I)
    s = re.sub(r'\b(пос|д|с|п|г|гт|гп|пгт|сп|нп|нт|волость)\.+\s*', ' ', s, flags=re.I)
    s = re.sub(r'\b(пос|волость)\s+', ' ', s, flags=re.I)
    s = re.sub(r'\bсадоводческое товарищество\s*|сад\.тов-во\.?\s*', ' ', s, flags=re.I)
    s = re.sub(r'[()]', ' ', s)
    s = re.sub(r'^район\s+', '', s, flags=re.I)
    s = re.sub(r'\s+район$', '', s, flags=re.I)
    return re.sub(r'\s+', ' ', s).strip(' .,')


def query(q: str):
    url = 'https://nominatim.openstreetmap.org/search?' + urllib.parse.urlencode(
        {'q': q, 'format': 'json', 'limit': 1, 'countrycodes': 'ru'}
    )
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    return (float(data[0]['lat']), float(data[0]['lon'])) if data else None


def lookup(q: str):
    for attempt in range(3):
        try:
            hit = query(q)
            time.sleep(1.1)
            return hit
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 503):
                time.sleep(60)
            else:
                time.sleep(5)
        except Exception:
            time.sleep(3)
    return None


def main() -> None:
    backup = DB.with_name(f'sand_before_coord_refine_{datetime.now():%Y%m%d_%H%M%S}.db')
    shutil.copy2(DB, backup)
    print('backup:', backup, flush=True)
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    b = sqlite3.connect(ROOT / 'inbound.db')
    cells = {r[0]: r[1] for r in b.execute('SELECT h3_res9, dept FROM zone_h3')}

    rows = con.execute(
        "SELECT task_number, address, district, settlement, lat, lng FROM owntask "
        "WHERE lat IS NOT NULL AND lng IS NOT NULL"
    ).fetchall()
    unresolved = [r for r in rows if cells.get(h3.latlng_to_cell(float(r['lat']), float(r['lng']), 9)) is None]
    groups = {}
    for r in unresolved:
        groups.setdefault((clean(r['district'] or ''), clean(r['settlement'] or '')), []).append(r)
    print('unresolved:', len(unresolved), 'localities:', len(groups), flush=True)

    updated = outside = failed = 0
    for i, (key, group) in enumerate(groups.items(), 1):
        district, settlement = key
        district_q = f'{district} район' if district and 'район' not in district else district
        print(f'[{i}/{len(groups)}] {settlement or district_q}', flush=True)
        hit = lookup(', '.join(x for x in ('Россия', 'Ленинградская область', district_q, settlement) if x))
        if hit is None:
            failed += 1
            continue
        lat, lng = hit
        if cells.get(h3.latlng_to_cell(lat, lng, 9)) is None:
            outside += 1
            continue
        cell12 = h3.latlng_to_cell(lat, lng, 12)
        for r in group:
            con.execute(
                "UPDATE owntask SET lat=?, lng=?, h3_res12=?, coord_source='nominatim' WHERE task_number=?",
                (lat, lng, cell12, r['task_number']),
            )
        con.commit()
        updated += len(group)
        print(f'  updated {len(group)}', flush=True)

    print(f'DONE updated={updated} outside={outside} failed={failed}', flush=True)
    con.close()
    b.close()


if __name__ == '__main__':
    main()
