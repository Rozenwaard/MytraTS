"""Добавляет замещающий тариф «Сезонное использование» в mytra.db.

Запуск на сервере/машине с доступом к целевой mytra.db:
    python scripts/migrate_seasonal_tariff.py "C:\\path\\to\\prod\\mytra.db"

Скрипт идемпотентный: повторный запуск не сбрасывает уже изменённые значения,
если они заполнены. Норматив: 5 (и для плановых, и для внеплановых).
"""
import sqlite3
import sys
from pathlib import Path

TITLE = 'Сезонное использование (замещающий тариф)'
SHORT = 'Сезонное использование'
DETAIL = 'Сезонное использование'
CUSTOMER = 'РЛЭ'
NORM = 5
PLANNED = 5


def migrate(target_path: Path) -> None:
    if not target_path.exists():
        raise SystemExit(f'Нет файла: {target_path}')
    db = sqlite3.connect(target_path)
    cur = db.cursor()
    cols = {r[1] for r in cur.execute('PRAGMA table_info(work_catalog)')}
    if not cols:
        raise SystemExit('В базе нет таблицы work_catalog')
    need = {'customer', 'title', 'short', 'norm', 'price', 'kind', 'planned', 'detail'}
    missing = sorted(need - cols)
    if missing:
        raise SystemExit('В work_catalog нет колонок: ' + ', '.join(missing))

    row = cur.execute(
        "SELECT id, norm, planned FROM work_catalog "
        "WHERE kind='replacement' AND detail=? AND (customer=? OR customer IS NULL) "
        "ORDER BY CASE WHEN customer=? THEN 0 ELSE 1 END, id LIMIT 1",
        (DETAIL, CUSTOMER, CUSTOMER),
    ).fetchone()
    if row:
        row_id, norm, planned = row
        sets, params = [], []
        if norm is None:
            sets.append('norm=?')
            params.append(NORM)
        if planned is None:
            sets.append('planned=?')
            params.append(PLANNED)
        if sets:
            cur.execute(f'UPDATE work_catalog SET {", ".join(sets)} WHERE id=?', (*params, row_id))
            print(f'work_catalog id={row_id}: заполнен недостающий норматив')
        else:
            print(f'work_catalog id={row_id}: тариф уже есть (norm={norm}, planned={planned})')
    else:
        cur.execute(
            "INSERT INTO work_catalog(customer, title, short, norm, price, kind, planned, detail) "
            "VALUES (?, ?, ?, ?, NULL, 'replacement', ?, ?)",
            (CUSTOMER, TITLE, SHORT, NORM, PLANNED, DETAIL),
        )
        print(f'work_catalog: добавлен id={cur.lastrowid} «{SHORT}» norm={NORM}, planned={PLANNED}')

    db.commit()
    db.close()


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit('Укажите путь к целевой mytra.db')
    migrate(Path(sys.argv[1]))
