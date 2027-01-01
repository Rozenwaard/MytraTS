"""Импорт новых заданий inbound → owntask и повторная синхронизация полей."""
import calendar
import hashlib
import io
import json
import os
import re
import sqlite3
import uuid
from datetime import date, datetime
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
INBOUND_DB = Path(os.environ.get('INBOUND_DB', ROOT / 'inbound.db'))
SAND_DB = Path(os.environ.get('SAND_DB', ROOT / 'sand.db'))

INBOUND_TASK_TYPES = ('Плановый', 'Внеплановый')
INBOUND_FL_YUL = ('ФЛ', 'ЮЛ')
INBOUND_WORK_TYPES = ('Проверка', 'Инструментальная проверка', 'Допуск ПУ',
                       'Проверка РО', 'Восстановление опроса')
# Сеть (grid) → код источника. Новые метки: СЭС, ГтЭС, СПбВЭС, ТхЭС.
INBOUND_GRIDS = (
    ('ВЭС', 'ves'),
    ('ГтЭС', 'gtes'),
    ('КнЭС', 'knes'),
    ('НлЭС', 'nles'),
    ('СЭС', 'ses'),
    ('СПбВЭС', 'spbves'),
    ('ТхЭС', 'thves'),
    ('ЮЭС', 'yues'),
)
INBOUND_GRID_MAP = dict(INBOUND_GRIDS)
INBOUND_GRID_ALIASES = {'ТхвЭС': 'ТхЭС', 'СПбВС': 'СПбВЭС'}
INBOUND_FILE_HEADERS = (
    'Номер договора', 'Тип ПУ', 'Номер ПУ', 'Количество фаз',
    'Договорное подразделение', 'Субъект Федерации', 'Район субъекта Федерации',
    'Населенный пункт', 'Тип объекта', 'Тип дома', 'Id_ТУ',
    'Место установки прибора учета', 'Статус договора (ист.)', 'Наименование ТП',
    'Адрес по фактическому месту', 'Фамилия', 'Имя', 'Отчество',
    'Номер телефона (для уведомления)', 'Мобильный телефон', 'Электронная почта',
    'Балансовая принадлежность', 'Количество тарифов', 'Год выпуска', 'МПИ',
    'I ном. и макс.', 'U ном. и макс.', 'Номер пломбы', 'Разр. целой части',
    'Разр. дробной части', 'Дата окончания поверки', 'Место опломбирования',
)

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
        for col in ('imported_at', 'imported_task_number', 'department_our', 'fl_yul'):
            if col not in cols:
                con.execute(f'ALTER TABLE incoming_tasks ADD COLUMN {col} TEXT')
        return
    cols = {r[1] for r in con.execute('PRAGMA table_info(owntask)')}
    for col in ('task_uid', 'source', 'basis', 'zone_dept', 'zone_source', 'imported_at', 'meter_high', 'reestr_number', 'reestr_date', 'report', 'duplicate_of'):
        if col not in cols:
            con.execute(f'ALTER TABLE owntask ADD COLUMN {col} TEXT')
    con.execute('CREATE UNIQUE INDEX IF NOT EXISTS ux_owntask_task_uid ON owntask(task_uid)')


def _full_dept(short: str | None, fallback: str | None) -> str | None:
    return FULL_DEPT.get(short or '') or fallback


CANON = set(FULL_DEPT.values())
ALIASES = {
    'приозерское': 'Приозерское отделение',
    'рощинское': 'Выборгское отделение',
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
            now, now, now, r['fl_yul'] or 'ФЛ', None,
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
        SELECT task_uid, lat, lng, h3_res12, coord_source, work_type, task_type, fl_yul, priority,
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
            sets += ['work_type=?', 'task_type=?', 'priority=?', 'fl_yul=?', 'address=?', 'district=?', 'settlement=?', 'region=?']
            params += [r['work_type'], r['task_type'], r['priority'], r['fl_yul'] or 'ФЛ',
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
    cleaned = cleanup_synced_geo(inbound, sand)
    inbound.close()
    sand.close()
    return {'geo': updated_geo, 'fields': updated_fields, 'departments': updated_departments,
            'skipped': skipped, 'cleaned': cleaned}


def cleanup_synced_geo(inbound: sqlite3.Connection, sand: sqlite3.Connection) -> int:
    """Удаляет из inbound старые строки, уже перенесённые в sand и с полным гео."""
    sand_uids = {
        r['task_uid'] for r in sand.execute(
            'SELECT task_uid FROM owntask WHERE task_uid IS NOT NULL')
    }
    if not sand_uids:
        return 0
    rows = inbound.execute("""
        SELECT task_uid FROM incoming_tasks
        WHERE imported_at IS NOT NULL
          AND lat IS NOT NULL AND lng IS NOT NULL
          AND h3_res12 IS NOT NULL AND TRIM(h3_res12) <> ''
    """).fetchall()
    uids = [r['task_uid'] for r in rows if r['task_uid'] in sand_uids]
    if not uids:
        return 0
    for uid in uids:
        inbound.execute('DELETE FROM incoming_geocode WHERE task_uid=?', (uid,))
        inbound.execute('DELETE FROM incoming_tasks WHERE task_uid=?', (uid,))
    inbound.commit()
    return len(uids)


def upload_options() -> dict:
    """Справочники для формы добавления новых заданий в inbound."""
    return {
        'task_types': list(INBOUND_TASK_TYPES),
        'fl_yul': list(INBOUND_FL_YUL),
        'work_types': list(INBOUND_WORK_TYPES),
        'grids': [{'grid': grid, 'source': source} for grid, source in INBOUND_GRIDS],
        'customer': 'РЛЭ',
    }


def _upload_cell(value) -> str:
    if value is None:
        return ''
    if isinstance(value, datetime):
        return value.strftime('%d.%m.%Y')
    return str(value).strip()


def _upload_norm_addr(value) -> str:
    s = str(value or '').strip()
    s = re.sub(r'^\s*undefined\s*,?\s*', '', s, flags=re.I)
    s = re.sub(r'^\d{6}\s*,?\s*', '', s)
    s = re.sub(r'(?i)\bдом\s*№\s*', '', s)
    s = re.sub(r'(?i)\bг\.\s*', '', s)
    s = re.sub(r'(?i)\bтер\.\s*', 'территория ', s)
    s = re.sub(r'(?i)\bд\.\s*', ' ', s)
    s = re.sub(r'(?i)\bк\.\s*', ' ', s)
    s = re.sub(r'(?i)\bкв\.?\s*б/н', '', s)
    s = re.sub(r'(?i)\bкв\.\s*\S+', '', s)
    s = re.sub(r'(?i)\bпом\.\s*', ' ', s)
    s = re.sub(r'(?i)помещение\s*\d+', '', s)
    s = re.sub(r'(?i)фиктивное\s*\d+', '', s)
    s = re.sub(r'(?i)\bпр-кт\b', 'проспект', s)
    s = re.sub(r'(?i)\bпр\.\s*', 'проспект ', s)
    s = re.sub(r'(?i)\bпр-д\b', 'проезд', s)
    s = re.sub(r'(?i)\bул\.', 'улица', s)
    s = re.sub(r'(?i)\bул\b', 'улица', s)
    s = re.sub(r'(?i)\bпер\b', 'переулок', s)
    s = re.sub(r'(?i)\bш\.\s*', 'шоссе ', s)
    s = re.sub(r'(?i)улица\.', 'улица', s)
    s = s.replace('№', ' ')
    s = re.sub(r'\s+', ' ', s)
    s = re.sub(r'\s*,\s*', ', ', s)
    return s.strip(' ,')


def _default_due_date(fl_yul: str, today: date | None = None) -> str:
    today = today or date.today()
    if fl_yul == 'ЮЛ':
        last = calendar.monthrange(today.year, today.month)[1]
        return date(today.year, today.month, last).isoformat()
    due = date(today.year, today.month, 24)
    if today > due:
        year = today.year + (1 if today.month == 12 else 0)
        month = 1 if today.month == 12 else today.month + 1
        due = date(year, month, 24)
    return due.isoformat()


def upload_batch(
    file_bytes: bytes,
    filename: str,
    *,
    task_type: str,
    fl_yul: str,
    work_type: str,
    grid: str,
    basis: str,
    due_date: str | None = None,
) -> dict:
    """Разбирает кусок обогащённой выгрузки и добавляет строки в inbound."""
    from services.rks import WORK_TYPES

    task_type = (task_type or '').strip()
    fl_yul = (fl_yul or '').strip()
    work_type = (work_type or '').strip()
    grid_raw = (grid or '').strip()
    grid = INBOUND_GRID_ALIASES.get(grid_raw, grid_raw)
    basis = (basis or '').strip()
    if task_type not in INBOUND_TASK_TYPES:
        raise ValueError('Некорректный тип задания')
    if fl_yul not in INBOUND_FL_YUL:
        raise ValueError('Некорректный ФЛ/ЮЛ')
    if work_type not in WORK_TYPES:
        raise ValueError('Некорректное поручение')
    if grid not in INBOUND_GRID_MAP:
        raise ValueError('Некорректная сеть')
    if not basis:
        raise ValueError('Не заполнено основание')

    due_date = (due_date or '').strip()
    if due_date:
        try:
            date.fromisoformat(due_date)
        except ValueError as exc:
            raise ValueError('Срок должен быть в формате YYYY-MM-DD') from exc
    else:
        due_date = _default_due_date(fl_yul)

    if not file_bytes:
        raise ValueError('Файл не приложен')
    try:
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError('Не удалось прочитать Excel-файл') from exc
    ws = wb.worksheets[0]
    header = None
    header_row = None
    for row_number, values in enumerate(ws.iter_rows(min_row=1, max_row=10, values_only=True), 1):
        vals = [_upload_cell(v) for v in values]
        if 'Номер договора' in vals:
            header = vals
            header_row = row_number
            break
    if header is None:
        wb.close()
        raise ValueError('В файле не найдена строка заголовков (Номер договора)')
    missing = [h for h in INBOUND_FILE_HEADERS if h not in header]
    if missing:
        wb.close()
        raise ValueError('В файле нет колонок: ' + ', '.join(missing))
    idx = {h: i for i, h in enumerate(header)}

    source = INBOUND_GRID_MAP[grid]
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    batch_id = f'upload-{uuid.uuid4().hex[:12]}-{source}'
    file_hash = hashlib.sha256(file_bytes).hexdigest()
    reverse_full = {v: k for k, v in FULL_DEPT.items()}
    rows = []
    skipped = 0
    for row_number, raw in enumerate(ws.iter_rows(min_row=header_row + 1, values_only=True), header_row + 1):
        if not raw or not raw[idx['Номер договора']] or not raw[idx['Id_ТУ']]:
            skipped += 1
            continue
        d = {h: _upload_cell(raw[i]) for h, i in idx.items()}
        dept = _canonical(d.get('Договорное подразделение'), None, {}, None)
        zone = reverse_full.get(dept) if dept else None
        prefix = PREFIX.get(zone) if zone else None
        zone_source = 'district' if dept else 'no_geometry'
        raw_json = json.dumps(d, ensure_ascii=False, sort_keys=True, default=str)
        rows.append({
            'task_uid': str(uuid.uuid4()),
            'batch_id': batch_id,
            'source': source,
            'source_row': row_number,
            'dept_prefix': prefix,
            'year': datetime.now().year,
            'tu_id': d.get('Id_ТУ'),
            'contract_number': d.get('Номер договора'),
            'consumer_name': ' '.join(x for x in (d.get('Фамилия'), d.get('Имя'), d.get('Отчество')) if x).strip(),
            'department': dept,
            'department_our': dept,
            'region': d.get('Субъект Федерации'),
            'district': d.get('Район субъекта Федерации'),
            'settlement': d.get('Населенный пункт'),
            'address': d.get('Адрес по фактическому месту'),
            'address_norm': _upload_norm_addr(d.get('Адрес по фактическому месту')),
            'object_type': d.get('Тип объекта'),
            'house_type': d.get('Тип дома'),
            'meter_model': d.get('Тип ПУ'),
            'meter_serial': d.get('Номер ПУ'),
            'phase': d.get('Количество фаз'),
            'tariff_count': d.get('Количество тарифов'),
            'meter_year': d.get('Год выпуска'),
            'mpi': d.get('МПИ'),
            'current_rating': d.get('I ном. и макс.'),
            'voltage_rating': d.get('U ном. и макс.'),
            'seal_number': d.get('Номер пломбы'),
            'seal_place': d.get('Место опломбирования'),
            'digits_int': d.get('Разр. целой части'),
            'digits_frac': d.get('Разр. дробной части'),
            'verification_date': d.get('Дата окончания поверки'),
            'meter_installation_place': d.get('Место установки прибора учета'),
            'phone_notify': d.get('Номер телефона (для уведомления)'),
            'phone_mobile': d.get('Мобильный телефон'),
            'email': d.get('Электронная почта'),
            'balance_ownership': d.get('Балансовая принадлежность'),
            'contract_status': d.get('Статус договора (ист.)'),
            'tp_name': d.get('Наименование ТП'),
            'raw_json': raw_json,
            'normalized_hash': hashlib.sha256(raw_json.encode('utf-8')).hexdigest(),
            'status': 'new',
            'selected': 1,
            'existing_in_sand': 0,
            'basis': basis,
            'zone_dept': zone,
            'zone_source': zone_source,
            'customer': 'РЛЭ',
            'grid': grid,
            'due_date': due_date,
            'work_type': work_type,
            'task_type': task_type,
            'priority': None,
            'lat': None,
            'lng': None,
            'h3_res12': None,
            'coord_source': None,
            'imported_at': None,
            'imported_task_number': None,
            'fl_yul': fl_yul,
            'created_at': now,
            'updated_at': now,
        })
    wb.close()
    if not rows:
        raise ValueError('В файле нет строк для загрузки')

    con = _connect(INBOUND_DB)
    _ensure_schema(con, inbound=True)
    with con:
        con.execute(
            'INSERT INTO import_batches(batch_id, source, source_file, file_hash, imported_at, row_count, notes) '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            (batch_id, source, filename, file_hash, now, len(rows),
             f'Форма MytraGo: {basis}; {work_type}; {task_type}; {fl_yul}; сеть {grid}'),
        )
        column_names = [
            'task_uid', 'batch_id', 'source', 'source_row', 'task_number', 'dept_prefix', 'year',
            'tu_id', 'contract_number', 'consumer_name', 'department', 'department_our',
            'region', 'district', 'settlement', 'address', 'address_norm', 'object_type',
            'house_type', 'meter_model', 'meter_serial', 'phase', 'tariff_count', 'meter_year',
            'mpi', 'current_rating', 'voltage_rating', 'seal_number', 'seal_place',
            'digits_int', 'digits_frac', 'verification_date', 'meter_installation_place',
            'phone_notify', 'phone_mobile', 'email', 'balance_ownership', 'contract_status',
            'tp_name', 'raw_json', 'normalized_hash', 'status', 'selected', 'existing_in_sand',
            'basis', 'order_batch_id', 'order_row', 'zone_dept', 'zone_source', 'customer',
            'grid', 'due_date', 'work_type', 'task_type', 'priority', 'lat', 'lng', 'h3_res12',
            'coord_source', 'imported_at', 'imported_task_number', 'fl_yul', 'created_at', 'updated_at',
        ]
        values = []
        for r in rows:
            values.append(tuple(r.get(c) for c in column_names))
        con.executemany(
            f'INSERT INTO incoming_tasks ({", ".join(column_names)}) '
            f'VALUES ({", ".join("?" for _ in column_names)})',
            values,
        )
        con.executemany(
            "INSERT INTO incoming_geocode(task_uid, address_norm, lat, lng, accuracy, provider, status, updated_at) "
            "VALUES (?, ?, NULL, NULL, NULL, 'nominatim', 'pending', ?)",
            [(r['task_uid'], r['address_norm'], now) for r in rows],
        )
    con.close()
    return {
        'success': True, 'inserted': len(rows), 'skipped': skipped,
        'batch_id': batch_id, 'source': source, 'grid': grid,
        'work_type': work_type, 'task_type': task_type, 'fl_yul': fl_yul,
        'basis': basis, 'due_date': due_date, 'geocode_pending': len(rows),
    }
