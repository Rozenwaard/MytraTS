"""Переносит район / субъект / координаты из 221_bez_rayona.xlsx в inbound.db.

- district / region — из файла (колонка settlement: СПБ/ЛО → субъект).
- settlement        — из скобок адреса («ул. Коммунаров (Горелово)» → «Горелово»), иначе пусто.
- lat/lng           — координаты населённого пункта (Nominatim), иначе центра района.
- h3_res12          — пересчитывается по координатам.

Run: python scripts/apply_221_bez_rayona.py [--dry]
"""
import json
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / 'inbound.db'
XLSX = ROOT / '221_bez_rayona.xlsx'
UA = {'User-Agent': 'MytraTS/1.0 (apply 221 districts)'}
PAREN = re.compile(r'\(([^)]+)\)')
REGION_DB = {'СПБ': 'г. Санкт-Петербург', 'ЛО': 'обл. Ленинградская'}
REGION_Q = {'СПБ': 'Санкт-Петербург', 'ЛО': 'Ленинградская область'}

CACHE: dict[str, dict | None] = {}

# Проверенные координаты населённых пунктов (Nominatim путает Александровскую и Пушкин).
KNOWN = {
    'Горелово': (59.7805, 30.1399),
    'Сергиево': (59.8283, 30.0855),
    'Торики': (59.7806, 30.1098),
    'Старо-Паново': (59.8160, 30.1748),
    'Красное Село': (59.7338, 30.0862),
    'Волхонское': (59.7391, 30.3160),
    'Александровская': (59.7300, 30.3950),
    'Пушкин': (59.7236, 30.4127),
    'Павловск': (59.6830, 30.4350),
    'Колпино': (59.7491, 30.5971),
    'Понтонный': (59.7829, 30.6310),
    'Усть-Славянка': (59.8251, 30.5454),
    'ПЕТРО-СЛАВЯНКА': (59.8032, 30.5109),
    'Петро-Славянка': (59.8032, 30.5109),
    'Куттузи': (59.7559, 30.0629),
}
DISTRICTS = {
    'Красносельский': (59.7818, 30.1212),
    'Пушкинский': (59.7318, 30.4245),
    'Московский': (59.8278, 30.3165),
    'Колпинский': (59.7491, 30.5971),
    'Ломоносовский': (59.7559, 30.0629),
    'Невский': (59.8708, 30.4660),
}


def nominatim(query: str) -> dict | None:
    if query in CACHE:
        return CACHE[query]
    url = 'https://nominatim.openstreetmap.org/search?' + urllib.parse.urlencode(
        {'q': query, 'format': 'jsonv2', 'addressdetails': 1, 'limit': 1})
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            data = json.load(r)
    except Exception:
        data = []
    time.sleep(1.1)
    CACHE[query] = data[0] if data else None
    return CACHE[query]


def coords_for(settlement: str | None, district: str, subject: str):
    if settlement:
        for key, (lat, lng) in KNOWN.items():
            if key.lower() == settlement.lower():
                return lat, lng, 'settlement'
        region_q = REGION_Q.get(subject, 'Санкт-Петербург')
        d = nominatim(f'{settlement}, {region_q}, Россия')
        if d:
            return float(d['lat']), float(d['lon']), 'settlement'
    if district in DISTRICTS:
        lat, lng = DISTRICTS[district]
        return lat, lng, 'district'
    region_q = REGION_Q.get(subject, 'Санкт-Петербург')
    d = nominatim(f'{district} район, {region_q}, Россия')
    if d:
        return float(d['lat']), float(d['lon']), 'district'
    return None, None, None


def main() -> None:
    dry = '--dry' in sys.argv
    wb = openpyxl.load_workbook(XLSX, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    hdr = rows[0]
    data = [dict(zip(hdr, r)) for r in rows[1:]]

    try:
        import h3
        h3_ok = True
    except Exception:
        h3_ok = False

    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    sand = sqlite3.connect(ROOT / 'sand.db', timeout=30)
    sand.row_factory = sqlite3.Row
    updated = missing = 0
    settlements = set()
    seen = set()
    for r in data:
        tn = (r.get('task_number') or '').strip()
        subject = (r.get('settlement') or '').strip()
        district = (r.get('district') or '').strip()
        address = (r.get('address') or '')
        if not tn or not district or not subject:
            missing += 1
            continue
        m = PAREN.search(address)
        settlement = m.group(1).strip() if m else None
        settlements.add((settlement, district, subject))
        lat, lng, src = coords_for(settlement, district, subject)
        region = REGION_DB.get(subject, '')
        h3c = None
        if h3_ok and lat is not None and lng is not None:
            try:
                h3c = h3.latlng_to_cell(lat, lng, 12)
            except Exception:
                h3c = None
        uid_row = sand.execute("SELECT task_uid FROM owntask WHERE task_number=?", (tn,)).fetchone()
        uid = uid_row['task_uid'] if uid_row else None
        if dry:
            key = (settlement, district, subject)
            if key not in seen:
                seen.add(key)
                print(f'{region:22} {district:16} {settlement or "-":16} -> {lat},{lng} ({src}) uid={bool(uid)}')
            continue
        values = (district, region, settlement or '', lat, lng, src, h3c)
        if uid:
            cur = con.execute(
                "UPDATE incoming_tasks SET district=?, region=?, settlement=?, lat=?, lng=?, "
                "coord_source=?, h3_res12=?, updated_at=datetime('now') WHERE task_uid=?", values + (uid,))
        else:
            cur = con.execute(
                "UPDATE incoming_tasks SET district=?, region=?, settlement=?, lat=?, lng=?, "
                "coord_source=?, h3_res12=?, updated_at=datetime('now') WHERE task_number=?", values + (tn,))
        updated += cur.rowcount
    if not dry:
        con.commit()
    print('rows:', len(data), '| updated:', updated, '| missing/empty:', missing,
          '| distinct settlements:', len(settlements), '| dry:', dry)
    con.close()


if __name__ == '__main__':
    main()
