"""Assign department by admin district (file «Деление потребителей», sheet 2).

Primary: district -> department. Fallback: geometry (zone_h3 by coords).
Run: python scripts/assign_departments_by_district.py  [--dry]
"""
import os
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from services.inbound import FULL_DEPT  # noqa: E402

INBOUND = Path(os.environ.get('INBOUND_DB', ROOT / 'inbound.db'))
SAND = Path(os.environ.get('SAND_DB', ROOT / 'sand.db'))

# район (нормализованный) -> короткое отделение — Ленинградская область (17 районов).
DISTRICT_DEPT = {
    'всеволожский': 'Всеволожск',
    'выборгский': 'Выборг',
    'гатчинский': 'Гатчина',
    'кингисеппский': 'Кингисепп',
    'волосовский': 'Кингисепп',
    'сланцевский': 'Кингисепп',
    'лужский': 'Луга',
    'волховский': 'Новая Ладога',
    'лодейнопольский': 'Новая Ладога',
    'подпорожский': 'Новая Ладога',
    'ломоносовский': 'Петродворец',
    'приозерский': 'Приозерск',
    'бокситогорский': 'Тихвин',
    'тихвинский': 'Тихвин',
    'киришский': 'Тихвин',
    'кировский': 'Тосно',
    'тосненский': 'Тосно',
}
# Санкт-Петербург (районы) -> отделение. «Выборгский» тут Курорт, а не Выборг.
SPB_DISTRICT_DEPT = {
    'красногвардейский': 'Всеволожск',
    'невский': 'Всеволожск',
    'курортный': 'Курорт',
    'приморский': 'Курорт',
    'выборгский': 'Курорт',
    'кронштадтский': 'Курорт',
    'петродворцовый': 'Петродворец',
    'красносельский': 'Петродворец',
    'московский': 'Пушкин',
    'пушкинский': 'Пушкин',
    'колпинский': 'Пушкин',
}
# уточнение по поселению (внутри района): Север 1 -> Сертолово, Север 2 -> Всеволожск,
# анклав Виллозское -> Пушкин.
SETTLEMENT_DEPT = {
    'виллозское': 'Пушкин',
    # Север 1 (Сертолово)
    'кузьмоловское': 'Сертолово', 'муринское': 'Сертолово', 'сертоловское': 'Сертолово',
    'токсовское': 'Сертолово', 'агалатовское': 'Сертолово', 'бугровское': 'Сертолово',
    'куйвозовское': 'Сертолово', 'лесколовское': 'Сертолово', 'новодевяткинское': 'Сертолово',
    'юкковское': 'Сертолово',
    # Север 2 (Всеволожск)
    'всеволожское': 'Всеволожск', 'дубровское': 'Всеволожск', 'заневское': 'Всеволожск',
    'морозовское': 'Всеволожск', 'рахьинское': 'Всеволожск', 'свердловское': 'Всеволожск',
    'колтушское': 'Всеволожск', 'романовское': 'Всеволожск', 'щегловское': 'Всеволожск',
    # СПб (посёлки/города без района в адресе) -> отделение
    'красное село': 'Петродворец', 'петергоф': 'Петродворец', 'ломоносов': 'Петродворец',
    'стрельна': 'Петродворец',
    'павловск': 'Пушкин', 'александровская': 'Пушкин', 'тярлево': 'Пушкин',
    'колпино': 'Пушкин',
    'петро-славянка': 'Пушкин', 'саперный': 'Пушкин', 'сапёрный': 'Пушкин',
    'понтонный': 'Пушкин', 'усть-ижора': 'Пушкин', 'шушары': 'Пушкин',
    'пушкин': 'Пушкин', 'заозерное': 'Пушкин',
    'сестрорецк': 'Курорт',
}


def norm_district(d: str | None) -> str:
    s = (d or '').strip().lower().replace('ё', 'е')
    for junk in ('р-н.', 'район', 'муниципальный'):
        s = s.replace(junk, '')
    return ' '.join(s.split())


DISTRICT_RE = re.compile(r'([А-ЯЁ][а-яё-]+)\s*р-н|р-н\.?\s*([А-ЯЁ][а-яё-]+)')


def district_from_address(address: str | None) -> str:
    """Достаёт район из адреса: «Приозерский р-н» / «р-н. Гатчинский»."""
    m = DISTRICT_RE.search(address or '')
    if not m:
        return ''
    return m.group(1) or m.group(2) or ''


def dept_by_district(
    district: str | None, settlement: str | None, address: str | None = '',
    region: str | None = '',
) -> str | None:
    st = (settlement or '').lower().replace('ё', 'е')
    for key, dept in SETTLEMENT_DEPT.items():
        if key in st:
            return dept
    d = norm_district(district)
    src = f'{district or ""} {address or ""}'.lower().replace('ё', 'е')
    region_src = (region or '').lower().replace('ё', 'е')
    is_spb = ('санкт-петербург' in src) or ('спб' in src) or ('санкт-петербург' in region_src) or region_src.strip() in ('спб', 'г. спб')
    table = SPB_DISTRICT_DEPT if is_spb else DISTRICT_DEPT
    for key, dept in table.items():
        if key in d:
            return dept
    return None


def create_mapping_table(con: sqlite3.Connection) -> None:
    """Справочник «район → отделение» в inbound (вкладка 2 «Деление потребителей»)."""
    con.execute('DROP TABLE IF EXISTS district_dept')
    con.execute(
        'CREATE TABLE district_dept ('
        'region TEXT NOT NULL, district TEXT NOT NULL, dept TEXT NOT NULL, '
        'PRIMARY KEY (region, district))')
    for region, table in (('ЛО', DISTRICT_DEPT), ('СПб', SPB_DISTRICT_DEPT)):
        for district, dept in table.items():
            con.execute(
                'INSERT OR REPLACE INTO district_dept (region, district, dept) VALUES (?,?,?)',
                (region, district.capitalize(), dept))
    # Уровень поселений (зона Всеволожск/Сертолово + анклав Виллози).
    con.execute('DROP TABLE IF EXISTS settlement_dept')
    con.execute(
        'CREATE TABLE settlement_dept (settlement TEXT PRIMARY KEY, dept TEXT NOT NULL)')
    for settlement, dept in SETTLEMENT_DEPT.items():
        con.execute(
            'INSERT OR REPLACE INTO settlement_dept (settlement, dept) VALUES (?,?)',
            (settlement.capitalize(), dept))
    con.commit()


def cell_departments(con: sqlite3.Connection) -> dict[str, str]:
    try:
        return {r['h3_res9']: r['dept'] for r in con.execute('SELECT h3_res9, dept FROM zone_h3')}
    except sqlite3.OperationalError:
        return {}


def assign(con: sqlite3.Connection, table: str, cells: dict[str, str], dry: bool) -> Counter:
    counters: Counter = Counter()
    rows = con.execute(f'SELECT * FROM {table}').fetchall()
    for r in rows:
        district = r['district'] if 'district' in r.keys() else None
        if not (district or '').strip():
            district = district_from_address(r['address'] if 'address' in r.keys() else '')
        settlement = r['settlement'] if 'settlement' in r.keys() else None
        cur = r['department'] if 'department' in r.keys() else None
        short = dept_by_district(
            district, settlement, r['address'] if 'address' in r.keys() else '',
            r['region'] if 'region' in r.keys() else '',
        )
        source = 'district'
        if not short:
            lat, lng = r['lat'], r['lng']
            short = None
            if lat is not None and lng is not None:
                try:
                    import h3
                    short = cells.get(h3.latlng_to_cell(float(lat), float(lng), 9))
                except Exception:
                    short = None
            source = 'geometry'
        dept = FULL_DEPT.get(short or '')
        if not dept:
            counters['unresolved'] += 1
            continue
        counters[source] += 1
        if dept == cur:
            counters['unchanged'] += 1
        else:
            counters['changed'] += 1
        if dry:
            continue
        if table == 'owntask':
            con.execute(
                'UPDATE owntask SET department=?, zone_dept=?, zone_source=? WHERE task_number=?',
                (dept, short, source, r['task_number']))
        else:
            con.execute(
                'UPDATE incoming_tasks SET department=?, department_our=?, zone_dept=?, zone_source=? '
                'WHERE task_uid=?', (dept, dept, short, source, r['task_uid']))
    con.commit()
    return counters


def main() -> None:
    dry = '--dry' in sys.argv
    cells: dict[str, str] = {}
    if INBOUND.exists():
        ic = sqlite3.connect(INBOUND, timeout=30)
        ic.row_factory = sqlite3.Row
        cells = cell_departments(ic)
        ic.close()
    print('zone_h3 cells:', len(cells))
    for db in (INBOUND, SAND):
        if not db.exists():
            print('skip', db)
            continue
        con = sqlite3.connect(db, timeout=30)
        con.row_factory = sqlite3.Row
        if db == INBOUND:
            create_mapping_table(con)
        print(db.name, 'cells:', len(cells))
        if db == INBOUND:
            print(' ', assign(con, 'incoming_tasks', cells, dry))
        else:
            print(' ', assign(con, 'owntask', cells, dry))
        print('  by department:')
        for row in con.execute(
                'SELECT department, COUNT(*) n FROM owntask GROUP BY department ORDER BY n DESC'
                if db == SAND else
                'SELECT department, COUNT(*) n FROM incoming_tasks GROUP BY department ORDER BY n DESC LIMIT 20'):
            print('   ', row[0], row[1])
        con.close()


if __name__ == '__main__':
    main()
