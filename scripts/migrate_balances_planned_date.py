"""Добавляет mobnuis.planned_date и заполняет его из выгрузки cf_doned_work.

Колонка файла — «Плановая дата выполнения задания». Сопоставление идёт по
`source_row` (номер строки Excel), тому же, что использует импорт Балансов.

Запуск (dry-run по умолчанию):
    python scripts/migrate_balances_planned_date.py \
        --db mytra.db --file "cf_doned_work (5).xlsx"
Применение:
    python scripts/migrate_balances_planned_date.py \
        --db mytra.db --file "cf_doned_work (5).xlsx" --apply
"""
from __future__ import annotations

import argparse
import sqlite3
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook


def _norm_header(value) -> str:
    return " ".join(str(value or "").replace("\n", " ").split()).strip().lower()


def _date_iso(value) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raw = str(value).strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y", "%Y.%m.%d"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Не удалось разобрать дату: {value!r}")


def _read_planned_by_row(path: Path) -> dict[int, str]:
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        rows = [list(row) for row in ws.iter_rows(values_only=True)]
    finally:
        wb.close()
    if not rows:
        raise SystemExit("В файле нет строк")

    header_idx = None
    headers: list[str] = []
    for idx, row in enumerate(rows):
        candidate = [_norm_header(cell) for cell in row]
        if "тип акта" in candidate and "вид работ" in candidate and "исполнитель" in candidate:
            header_idx = idx
            headers = candidate
            break
    if header_idx is None:
        raise SystemExit("Не найдена строка заголовков (нужны «Тип акта», «Вид работ», «Исполнитель»)")

    positions = {name: pos for pos, name in enumerate(headers) if name}
    target = positions.get(_norm_header("Плановая дата выполнения задания"))
    if target is None:
        raise SystemExit("В файле нет колонки «Плановая дата выполнения задания»")

    planned_by_row: dict[int, str] = {}
    for source_row, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        if not any(cell not in (None, "") for cell in row):
            continue
        value = row[target] if target < len(row) else None
        planned_by_row[source_row] = _date_iso(value)
    return planned_by_row


def migrate(db_path: Path, file_path: Path, apply: bool) -> None:
    if not db_path.exists():
        raise SystemExit(f"Нет файла базы: {db_path}")
    if not file_path.exists():
        raise SystemExit(f"Нет файла Excel: {file_path}")

    planned_by_row = _read_planned_by_row(file_path)
    con = sqlite3.connect(db_path)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "mobnuis" not in tables:
            raise SystemExit("В базе нет таблицы mobnuis")

        cols = {r[1] for r in con.execute("PRAGMA table_info('mobnuis')")}
        if "planned_date" not in cols:
            if apply:
                con.execute("ALTER TABLE mobnuis ADD COLUMN planned_date TEXT")
                con.commit()
                cols.add("planned_date")
                print("mobnuis.planned_date: добавлена")
            else:
                print("mobnuis.planned_date отсутствует (dry-run, будет добавлена при --apply)")

        rows = con.execute(
            "SELECT id, source_row, planned_date FROM mobnuis ORDER BY id"
        ).fetchall() if "planned_date" in cols else con.execute(
            "SELECT id, source_row, '' FROM mobnuis ORDER BY id"
        ).fetchall()

        matched = missing_source = blank_in_file = changed = 0
        preview: list[tuple[int, int, str]] = []
        for row_id, source_row, current in rows:
            if source_row is None:
                missing_source += 1
                continue
            planned = planned_by_row.get(int(source_row))
            if planned is None:
                missing_source += 1
                continue
            matched += 1
            if not planned:
                blank_in_file += 1
            if apply and (current or "") != planned:
                con.execute(
                    "UPDATE mobnuis SET planned_date = :planned WHERE id = :id",
                    {"planned": planned, "id": row_id},
                )
                changed += 1
            if len(preview) < 5:
                preview.append((row_id, int(source_row), planned))

        if apply:
            con.commit()
        print(
            f"Строк mobnuis: {len(rows)}; сопоставлено по source_row: {matched}; "
            f"не найдено в файле: {missing_source}; пустых дат в файле: {blank_in_file}; "
            f"обновлено: {changed if apply else 0}"
        )
        for row_id, source_row, planned in preview:
            print(f"  id={row_id} source_row={source_row} planned_date={planned or '—'}")
        if not apply:
            print("Dry-run: для записи добавь --apply")
    finally:
        con.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True, help="Путь к mytra.db")
    parser.add_argument("--file", required=True, help="Путь к выгрузке cf_doned_work*.xlsx")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    migrate(Path(args.db), Path(args.file), args.apply)
