"""Сверка района inbound по координатам с районом источника.

Правила: docs/АДРЕСА-И-РАЙОНЫ.md.

- район определяется по полигонам районов (`zone_geometry`, key district:*);
- район по координатам важнее района источника;
- для `accuracy=district/region` координата является fallback и не используется
  для переписывания (сначала нужно уточнить гео);
- отделение берётся из распределения район → отделение;
- sand.db не открывается и не изменяется.

Run:
    python scripts/reconcile_inbound_districts.py --dry
    python scripts/reconcile_inbound_districts.py --apply
"""
import argparse
import json
import re
import shutil
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.inbound import FULL_DEPT, PREFIX  # noqa: E402

INBOUND = ROOT / 'inbound.db'
REAL_ACCURACY = {'exact', 'locality'}


def point_in_ring(lon: float, lat: float, ring: list) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / (yj - yi) + xi
        ):
            inside = not inside
        j = i
    return inside


def geometry_contains(geom: dict, lon: float, lat: float) -> bool:
    if not geom:
        return False
    kind = geom.get('type')
    coords = geom.get('coordinates') or []
    if kind == 'Polygon':
        if not coords:
            return False
        return point_in_ring(lon, lat, coords[0]) and not any(
            point_in_ring(lon, lat, hole) for hole in coords[1:]
        )
    if kind == 'MultiPolygon':
        for polygon in coords:
            if polygon and point_in_ring(lon, lat, polygon[0]) and not any(
                point_in_ring(lon, lat, hole) for hole in polygon[1:]
            ):
                return True
    return False


def district_label(name: str) -> str:
    """Короткая подпись района в стиле источника."""
    if name == 'Виллозское ГП Ломоносовского МР':
        # Это не отдельный административный район: ГП входит в Ломоносовский МР.
        return 'р-н. Ломоносовский'
    if name.startswith('ЛО ') and name.endswith(' муниципальный район'):
        return 'р-н. ' + name[3:-len(' муниципальный район')]
    if name.startswith('СПб ') and name.endswith(' район'):
        return 'р-н. ' + name[4:-len(' район')]
    return name


def source_label(district: str | None) -> str:
    value = (district or '').strip()
    if not value:
        return ''
    if value.startswith('ЛО ') and value.endswith(' муниципальный район'):
        return district_label(value)
    if value.startswith('СПб ') and value.endswith(' район'):
        return district_label(value)
    value = re.sub(r'^\s*р-н\.?\s*', '', value, flags=re.IGNORECASE)
    return 'р-н. ' + value if value else ''


def load_polygons(con: sqlite3.Connection) -> list[dict]:
    priorities = {
        row['source_key']: row['mx']
        for row in con.execute(
            "SELECT source_key, MAX(priority) AS mx FROM zone_h3 "
            "WHERE source_key LIKE 'district:%' GROUP BY source_key"
        )
    }
    result = []
    for row in con.execute(
        "SELECT key, dept, geojson FROM zone_geometry "
        "WHERE key LIKE 'district:%' AND ok='1'"
    ):
        try:
            geom = json.loads(row['geojson'])
        except (TypeError, ValueError):
            continue
        result.append({
            'key': row['key'],
            'name': row['key'].split(':', 1)[1],
            'dept': row['dept'],
            'geom': geom,
            'priority': priorities.get(row['key'], 0),
        })
    return result


def find_district(polygons: list[dict], lat, lng) -> dict | None:
    if lat is None or lng is None:
        return None
    hits = [
        polygon for polygon in polygons
        if geometry_contains(polygon['geom'], float(lng), float(lat))
    ]
    return max(hits, key=lambda p: p['priority']) if hits else None


def apply_updates(con: sqlite3.Connection, updates: list[tuple]) -> None:
    con.executemany(
        "UPDATE incoming_tasks SET district=?, zone_dept=?, department=?, "
        "department_our=?, dept_prefix=?, zone_source='geometry', "
        "updated_at=datetime('now') WHERE task_uid=?",
        updates,
    )
    con.commit()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry', action='store_true', help='только отчёт')
    parser.add_argument('--apply', action='store_true', help='применить изменения')
    args = parser.parse_args()
    if args.dry and args.apply:
        parser.error('--dry и --apply одновременно не используются')

    con = sqlite3.connect(INBOUND)
    con.row_factory = sqlite3.Row
    polygons = load_polygons(con)
    rows = con.execute(
        "SELECT t.task_uid, t.region, t.district, t.department_our, "
        "t.zone_dept, t.lat, t.lng, g.accuracy "
        "FROM incoming_tasks t LEFT JOIN incoming_geocode g "
        "ON g.task_uid=t.task_uid WHERE t.selected=1"
    ).fetchall()

    counts = Counter()
    mismatch_pairs = Counter()
    updates = []
    examples = []
    for row in rows:
        polygon = find_district(polygons, row['lat'], row['lng'])
        if not polygon:
            counts['no_polygon'] += 1
            continue
        label = district_label(polygon['name'])
        src = source_label(row['district'])
        accuracy = row['accuracy'] or ''
        counts['polygon_hit'] += 1
        if accuracy not in REAL_ACCURACY:
            counts['fallback'] += 1
            if src and src.casefold() != label.casefold():
                counts['fallback_mismatch'] += 1
            continue
        counts['real'] += 1
        if src and src.casefold() != label.casefold():
            counts['district_mismatch'] += 1
            mismatch_pairs[(src, label, row['region'])] += 1
            if len(examples) < 15:
                examples.append((
                    row['task_uid'][:8], row['region'], src, label,
                    row['accuracy'], polygon['dept'],
                ))
        dept = FULL_DEPT.get(polygon['dept'])
        if not dept:
            counts['unknown_dept'] += 1
            continue
        if dept != row['department_our']:
            counts['department_change'] += 1
        updates.append((
            label, polygon['dept'], dept, dept,
            PREFIX.get(polygon['dept']), row['task_uid'],
        ))

    print('полигонов районов:', len(polygons))
    print('итог:', dict(counts))
    if examples:
        print('примеры расхождений (реальные координаты):')
        for item in examples:
            print(' ', item)
    if mismatch_pairs:
        print('топ расхождений (источник → координата):')
        for (src, label, region), n in mismatch_pairs.most_common(10):
            print(f'  {region}: {src} → {label}: {n}')

    if args.apply:
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup = INBOUND.with_name(f'inbound_before_district_reconcile_{stamp}.db')
        shutil.copy2(INBOUND, backup)
        print('backup:', backup)
        apply_updates(con, updates)
        print('обновлено строк:', len(updates))
    elif args.dry:
        print('dry-run: изменения не применялись')
    else:
        print('режим без --apply: изменения не применялись')
    con.close()


if __name__ == '__main__':
    main()
