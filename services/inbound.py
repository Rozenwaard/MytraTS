"""Импорт новых заданий inbound → owntask и повторная синхронизация полей."""
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INBOUND_DB = Path(os.environ.get('INBOUND_DB', ROOT / 'inbound.db'))
SAND_DB = Path(os.environ.get('SAND_DB', ROOT / 'sand.db'))

FULL_DEPT = {
    'Всеволожск': 'Всеволожское отделение',
    'Выборг': 'Выборгское отделение',
    'Гатчина': 'Гатчинское отделение',
    'Кингисепп': 'Кингисеппское отделение',
    'Курорт': 'Курортное отделение',
    'Луга': 'Лужское отделение',
    'Новая Ладога': 'Новоладожское отделение',
    'Петродворец': 'Петродворцовое отделение',
    'Приозерск': 'Приозерское отделение',
    'Пушкин': 'Пушкинское отделение',
    'Сертолово': 'Сертоловское отделение',
    'Тихвин': 'Тихвинское отделение',
    'Тосно': 'Тосненское отделение',
}
PREFIX = {
    'Всеволожск': 'Vs', 'Выборг': 'Vb', 'Гатчина': 'Gt', 'Кингисепп': 'Kn',
    'Курорт': 'Kr', 'Луга': 'Lg', 'Новая Ладога': 'Nl', 'Петродворец': 'Pt',
    'Приозерск': 'Pr', 'Пушкин': 'Ps', 'Сертолово': 'Sr', 'Тихвин': 'Th', 'Тосно': 'Ts',
}


def _connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=30000')
    return con


def _ensure_schema(con: sqlite3.Connection, inbound: bool = False) -> None:
    if inbound:
        cols = {r[1] for r in con.execute('PRAGMA table_info(incoming_tasks)')}
        for col in ('imported_at', 'imported_task_number', 'department_our'):
            if col not in cols:
                con.execute(f'ALTER TABLE incoming_tasks ADD COLUMN {col} TEXT')
        return
    cols = {r[1] for r in con.execute('PRAGMA table_info(owntask)')}
    for col in ('task_uid', 'source', 'basis', 'zone_dept', 'zone_source', 'imported_at', 'meter_high', 'reestr_number', 'reestr_date'):
        if col not in cols:
            con.execute(f'ALTER TABLE owntask ADD COLUMN {col} TEXT')
    con.execute('CREATE UNIQUE INDEX IF NOT EXISTS ux_owntask_task_uid ON owntask(task_uid)')


def _full_dept(short: str | None, fallback: str | None) -> str | None:
    return FULL_DEPT.get(short or '') or fallback


CANON = set(FULL_DEPT.values())
ALIASES = {
    'приозерское': 'Приозерское отделение',
    'рощинское': 'Курортное отделение',
    'выборгское': 'Выборгское отделение',
    'кингисеппское': 'Кингисеппское отделение',
    'тосненское': 'Тосненское отделение',
    'гатчинское': 'Гатчинское отделение',
    'пушкинское': 'Пушкинское отделение',
    'лужское': 'Лужское отделение',
    'лодейнопольское': 'Новоладожское отделение',
    'кировское': 'Тосненское отделение',
    'новоладожское': 'Новоладожское отделение',
    'курортное': 'Курортное отделение',
    'всеволожское': 'Всеволожское отделение',
    'петродворцовое': 'Петродворцовое отделение',
    'сертоловское': 'Сертоловское отделение',
    'тихвинское': 'Тихвинское отделение',
}


def _root_dept(value: str | None) -> str:
    s = (value or '').strip().lower().replace('ё', 'е')
    for suffix in (' отделение', ' осэ для бфл', ' осэ'):
        s = s.replace(suffix, '')
    return s.split()[0] if s else ''


def _canonical(current: str | None, zone: str | None, by_uid: dict[str, str], task_uid: str | None) -> str | None:
    current = (current or '').strip()
    if current in CANON:
        return current
    linked = by_uid.get(task_uid or '')
    if linked in CANON:
        return linked
    zoned = FULL_DEPT.get((zone or '').strip())
    if zoned in CANON:
        return zoned
    return ALIASES.get(_root_dept(current))


def normalize_departments(inbound: sqlite3.Connection, sand: sqlite3.Connection) -> int:
    """Приводит все отделения inbound/owntask к 13 нашим, без БФЛ-мусора."""
    by_uid = {r['task_uid']: r['department_our'] for r in inbound.execute(
        'SELECT task_uid, department_our FROM incoming_tasks WHERE department_our IS NOT NULL')}
    changed = 0
    for r in inbound.execute(
            'SELECT task_uid, department, department_our, zone_dept FROM incoming_tasks').fetchall():
        target = _canonical(r['department_our'] or r['department'], r['zone_dept'], by_uid, r['task_uid'])
        if target:
            inbound.execute(
                'UPDATE incoming_tasks SET department=?, department_our=? WHERE task_uid=?',
                (target, target, r['task_uid']))
        else:
            inbound.execute(
                'UPDATE incoming_tasks SET department=NULL, department_our=NULL WHERE task_uid=?',
                (r['task_uid'],))
        changed += 1

    for r in sand.execute(
            'SELECT task_number, task_uid, department, zone_dept FROM owntask').fetchall():
        current = (r['department'] or '').strip()
        target = _canonical(current, r['zone_dept'], by_uid, r['task_uid'])
        if target != current:
            sand.execute('UPDATE owntask SET department=? WHERE task_number=?', (target, r['task_number']))
            changed += 1
    inbound.commit()
    sand.commit()
    return changed


def _next_numbers(sand: sqlite3.Connection) -> dict[str, int]:
    counters: dict[str, int] = {}
    for row in sand.execute('SELECT task_number FROM owntask'):
        m = re.match(r'^(\d+)-([A-Za-z]{2})26$', row['task_number'] or '')
        if m:
            prefix = m.group(2)
            counters[prefix] = max(counters.get(prefix, 0), int(m.group(1)))
    return counters


def status() -> dict:
    if not INBOUND_DB.exists():
        return {'available': False, 'error': 'inbound.db не найден'}
    inbound = _connect(INBOUND_DB)
    _ensure_schema(inbound, inbound=True)
    sand = _connect(SAND_DB)
    _ensure_schema(sand)
    row = inbound.execute(
        'SELECT COUNT(*) AS selected, '
        'COALESCE(SUM(existing_in_sand=1),0) AS existing, '
        'COALESCE(SUM(existing_in_sand=0),0) AS new_rows, '
        'COALESCE(SUM(imported_at IS NOT NULL),0) AS imported, '
        'COALESCE(SUM(imported_at IS NULL AND existing_in_sand=0),0) AS new_pending, '
        'COALESCE(SUM(lat IS NOT NULL),0) AS geocoded '
        'FROM incoming_tasks WHERE selected=1'
    ).fetchone()
    result = {'available': True, **dict(row)}
    inbound.close()
    sand.close()
    return result


def import_new() -> dict:
    inbound = _connect(INBOUND_DB)
    sand = _connect(SAND_DB)
    _ensure_schema(inbound, inbound=True)
    _ensure_schema(sand)
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    counters = _next_numbers(sand)

    by_uid = {r['task_uid']: r for r in sand.execute('SELECT task_uid, task_number FROM owntask WHERE task_uid IS NOT NULL')}
    by_contract = {}
    for r in sand.execute('SELECT task_uid, task_number, contract_number FROM owntask WHERE contract_number IS NOT NULL'):
        by_contract.setdefault(re.sub(r'\s+', '', (r['contract_number'] or '').replace('/', '\\')).upper(), r)

    rows = inbound.execute("""
        SELECT * FROM incoming_tasks
        WHERE selected=1 AND imported_at IS NULL
        ORDER BY source, source_row
    """).fetchall()
    inserted = linked = skipped = errors = 0
    for r in rows:
        uid = r['task_uid']
        contract = re.sub(r'\s+', '', (r['contract_number'] or '').replace('/', '\\')).upper()
        existing = by_uid.get(uid) or (by_contract.get(contract) if r['existing_in_sand'] else None)
        if existing:
            dept = r['department_our'] or _full_dept(r['zone_dept'], r['department'])
            if not existing['task_uid']:
                sand.execute('UPDATE owntask SET task_uid=?, source=?, basis=?, zone_dept=?, zone_source=?, department=COALESCE(?, department) WHERE task_number=?',
                             (uid, r['source'], r['basis'], r['zone_dept'], r['zone_source'], dept, existing['task_number']))
            elif dept:
                sand.execute('UPDATE owntask SET department=? WHERE task_number=?', (dept, existing['task_number']))
            inbound.execute('UPDATE incoming_tasks SET imported_at=?, imported_task_number=? WHERE task_uid=?',
                            (now, existing['task_number'], uid))
            linked += 1
            continue
        prefix = r['dept_prefix'] or PREFIX.get(r['zone_dept'] or '')
        dept = r['department_our'] or _full_dept(r['zone_dept'], r['department'])
        if not prefix or not dept:
            errors += 1
            continue
        number = counters.get(prefix, 0) + 1
        while sand.execute('SELECT 1 FROM owntask WHERE task_number=?', (f'{number}-{prefix}26',)).fetchone():
            number += 1
        counters[prefix] = number
        task_number = f'{number}-{prefix}26'
        prior = None
        if r['source'] != 'test' and r['tu_id']:
            prior = sand.execute(
                "SELECT meter_high FROM owntask WHERE tu_id=? AND meter_high IS NOT NULL "
                "ORDER BY updated_at DESC LIMIT 1", (r['tu_id'],)).fetchone()
        inherited_meter_high = prior['meter_high'] if prior else None
        sand.execute('''
            INSERT INTO owntask (
              task_number, task_uid, source, basis, zone_dept, zone_source,
              tu_id, customer, grid, contract_number, consumer_name, phone_notify, phone_mobile,
              email, region, district, settlement, address, object_type, house_type,
              balance_ownership, tp_name, department, contract_status, meter_model, meter_serial,
              phase, tariff_count, meter_year, mpi, verification_date, current_rating, voltage_rating,
              seal_number, seal_place, digits_int, digits_frac, meter_installation_place, meter_high,
              work_type, task_type, due_date, priority, note, status, assignee,
              lat, lng, coord_source, h3_res12, created_at, updated_at, imported_at, fl_yul, tag
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            task_number, uid, r['source'], r['basis'], r['zone_dept'], r['zone_source'],
            r['tu_id'], r['customer'], r['grid'], r['contract_number'], r['consumer_name'],
            r['phone_notify'], r['phone_mobile'], r['email'], r['region'], r['district'], r['settlement'],
            r['address'], r['object_type'], r['house_type'], r['balance_ownership'], r['tp_name'],
            dept, r['contract_status'], r['meter_model'], r['meter_serial'], r['phase'],
            r['tariff_count'], r['meter_year'], r['mpi'], r['verification_date'], r['current_rating'],
            r['voltage_rating'], r['seal_number'], r['seal_place'], r['digits_int'], r['digits_frac'],
            r['meter_installation_place'], inherited_meter_high, r['work_type'], r['task_type'], r['due_date'], r['priority'],
            r['basis'], 'Создано', None, r['lat'], r['lng'], r['coord_source'], r['h3_res12'],
            now, now, now, 'ФЛ', None,
        ))
        inbound.execute('UPDATE incoming_tasks SET imported_at=?, imported_task_number=? WHERE task_uid=?',
                        (now, task_number, uid))
        by_uid[uid] = {'task_uid': uid, 'task_number': task_number}
        inserted += 1
    sand.commit()
    inbound.commit()
    normalized = normalize_departments(inbound, sand)
    inbound.close()
    sand.close()
    return {'inserted': inserted, 'linked': linked, 'skipped': skipped, 'errors': errors, 'normalized': normalized}


def sync_fields() -> dict:
    inbound = _connect(INBOUND_DB)
    sand = _connect(SAND_DB)
    _ensure_schema(inbound, inbound=True)
    _ensure_schema(sand)
    rows = inbound.execute("""
        SELECT task_uid, lat, lng, h3_res12, coord_source, work_type, task_type, priority,
               address, district, settlement, region,
               department_our, zone_dept, zone_source
        FROM incoming_tasks WHERE selected=1 AND imported_at IS NOT NULL
    """).fetchall()
    updated_geo = updated_fields = updated_departments = skipped = 0
    for r in rows:
        cur = sand.execute(
            'SELECT status, coord_source, zone_source, department FROM owntask WHERE task_uid=?',
            (r['task_uid'],),
        ).fetchone()
        if not cur:
            skipped += 1
            continue
        geo = r['lat'] is not None and r['lng'] is not None and cur['coord_source'] != 'report'
        fields = cur['status'] not in ('Выполнено', 'Отправлено')
        department = (
            fields
            and cur['zone_source'] != 'manual'
            and r['department_our']
            and r['department_our'] != cur['department']
        )
        if not geo and not fields:
            skipped += 1
            continue
        sets = []
        params = []
        if geo:
            sets += ['lat=?', 'lng=?', 'h3_res12=?', 'coord_source=?']
            params += [r['lat'], r['lng'], r['h3_res12'], r['coord_source']]
            updated_geo += 1
        if fields:
            sets += ['work_type=?', 'task_type=?', 'priority=?', 'address=?', 'district=?', 'settlement=?', 'region=?']
            params += [r['work_type'], r['task_type'], r['priority'],
                       r['address'], r['district'], r['settlement'], r['region']]
            updated_fields += 1
        if department:
            sets += ['department=?', 'zone_dept=?', 'zone_source=?']
            params += [r['department_our'], r['zone_dept'], r['zone_source'] or 'geometry']
            updated_departments += 1
        sets.append("updated_at=datetime('now')")
        params.append(r['task_uid'])
        sand.execute(f"UPDATE owntask SET {', '.join(sets)} WHERE task_uid=?", params)
    sand.commit()
    normalize_departments(inbound, sand)
    inbound.close()
    sand.close()
    return {'geo': updated_geo, 'fields': updated_fields, 'departments': updated_departments, 'skipped': skipped}
