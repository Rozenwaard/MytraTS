"""Re-geocode points that fall outside every department boundary.

Source rows often share one coarse district point. Resolve by locality first
(district + settlement), then by exact address only if locality is not inside
a boundary. A new point is accepted only if it falls inside a department
polygon (zone_h3).

Run:
    python scripts/refine_unresolved_coords.py
"""
import json
import os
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

ROOT = Path(__file__).resolve().parent.parent
INBOUND = Path(os.environ.get('INBOUND_DB', ROOT / 'inbound.db'))
UA = 'MytraGo/0.1 (refine unresolved coordinates; local)'


def connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=30000')
    return con


def clean(value: str) -> str:
    s = re.sub(r'\b(д|с|п|г|гп|пгт|рабочий посёлок|садоводческое товарищество|сад\.тов-во)\.*\s*', ' ', value or '', flags=re.I)
    s = re.sub(r'[()]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip(' .,')


def query(q: str) -> tuple[float, float] | None:
    url = 'https://nominatim.openstreetmap.org/search?' + urllib.parse.urlencode(
        {'q': q, 'format': 'json', 'limit': 1, 'countrycodes': 'ru'}
    )
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    return (float(data[0]['lat']), float(data[0]['lon'])) if data else None


def lookup(q: str) -> tuple[float, float] | None:
    for attempt in range(3):
        try:
            result = query(q)
            time.sleep(1.1)
            return result
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 503):
                wait = 60 * (attempt + 1)
                print('RATE', exc.code, 'sleep', wait, flush=True)
                time.sleep(wait)
            else:
                print('HTTP', exc.code, q[:90], flush=True)
                time.sleep(5)
        except Exception as exc:  # noqa: BLE001
            print('ERR', q[:90], exc, flush=True)
            time.sleep(3)
    return None


def main() -> None:
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup = INBOUND.with_name(f'inbound_before_coord_refine_{stamp}.db')
    shutil.copy2(INBOUND, backup)
    print('backup:', backup, flush=True)

    con = connect(INBOUND)
    cells = {r['h3_res9']: r['dept'] for r in con.execute('SELECT h3_res9, dept FROM zone_h3')}
    rows = con.execute(
        "SELECT task_uid, address_norm, district, settlement, region, lat, lng "
        "FROM incoming_tasks WHERE selected=1"
    ).fetchall()
    unresolved = []
    for r in rows:
        if r['lat'] is None or r['lng'] is None:
            unresolved.append(r)
            continue
        if cells.get(h3.latlng_to_cell(float(r['lat']), float(r['lng']), 9)) is None:
            unresolved.append(r)

    groups: dict[tuple[str, str, str], list[sqlite3.Row]] = {}
    for r in unresolved:
        key = (r['region'] or '', r['district'] or '', clean(r['settlement'] or ''))
        groups.setdefault(key, []).append(r)
    print('unresolved rows:', len(unresolved), 'localities:', len(groups), flush=True)

    updated = outside = failed = 0
    for i, (key, group) in enumerate(groups.items(), 1):
        region, district, settlement = key
        print(f'[{i}/{len(groups)}] {settlement or district}', flush=True)
        hit = None
        if settlement:
            hit = lookup(', '.join(x for x in ('Россия', region, district, settlement) if x))
        if hit is None and district:
            hit = lookup(', '.join(x for x in ('Россия', region, district) if x))

        if hit is None:
            failed += 1
        else:
            lat, lng = hit
            if cells.get(h3.latlng_to_cell(lat, lng, 9)) is None:
                outside += 1
            else:
                cell12 = h3.latlng_to_cell(lat, lng, 12)
                for r in group:
                    con.execute(
                        "UPDATE incoming_tasks SET lat=?, lng=?, h3_res12=?, coord_source='nominatim' "
                        "WHERE task_uid=?",
                        (lat, lng, cell12, r['task_uid']),
                    )
                con.execute(
                    "UPDATE incoming_geocode SET lat=?, lng=?, accuracy='locality', provider='nominatim', "
                    "status='ok', updated_at=datetime('now') WHERE address_norm IN "
                    f"({','.join('?' for _ in group)})",
                    (lat, lng, *[r['address_norm'] for r in group]),
                )
                con.commit()
                updated += len(group)

        if i % 10 == 0:
            print(f'[{i}/{len(groups)}] updated={updated} outside={outside} failed={failed}', flush=True)

    print(f'DONE updated={updated} outside={outside} failed={failed}', flush=True)
    con.close()


if __name__ == '__main__':
    main()
