"""Выгрузка выполненных РКС в форме передачи показаний ИПУ по МКД."""
from __future__ import annotations

from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

HEADERS = (
    "Лицевой счёт",
    "Адрес",
    "Квартира",
    "Дата показаний на",
    "Сумма",
    "Т1",
    "Т2",
    "Т3",
)
HEADER_FILLS = (
    "92D050", "92D050", "92D050", "92D050", "D9D9D9", "92D050", "92D050", "D9D9D9",
)
WIDTHS = (18, 134.57, 16.71, 27.43, 9.14, 15.43, 15.71, 12.29)


def _number(value: Any) -> float | int | None:
    text = str(value or "").strip().replace(" ", "").replace(",", ".")
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return int(number) if number.is_integer() else number


def _reading(value: Any) -> Any:
    number = _number(value)
    if number is not None:
        return number
    text = str(value or "").strip()
    return text or None


def _apartment(value: Any, object_type: Any) -> str:
    if (object_type or "").strip().upper() == "ИЖС":
        return "-"
    text = str(value or "").strip()
    return text or "-"


def _sum_t1_t2(t1: Any, t2: Any) -> float | int | None:
    first = _number(t1)
    second = _number(t2)
    if first is None and second is None:
        return None
    total = (first or 0) + (second or 0)
    return int(total) if float(total).is_integer() else total


def build_rks_readings_xlsx(rows: list[dict[str, Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Лист данных"

    thin = Side(style="thin", color="000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    font = Font(name="Times New Roman", size=12, bold=True)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for index, header in enumerate(HEADERS, start=1):
        cell = ws.cell(row=1, column=index, value=header)
        cell.font = font
        cell.fill = PatternFill("solid", fgColor=HEADER_FILLS[index - 1])
        cell.alignment = center
        cell.border = border
    ws.row_dimensions[1].height = 54.75
    for index, width in enumerate(WIDTHS, start=1):
        ws.column_dimensions[chr(64 + index)].width = width
    ws.auto_filter.ref = "A1:H1"

    for row in rows:
        account = str(row.get("energy_object_code") or row.get("contract_number") or "").strip()
        object_type = row.get("object_type")
        t1 = row.get("t1")
        t2 = row.get("t2")
        ws.append([
            account,
            str(row.get("address") or "").strip(),
            _apartment(row.get("apartment"), object_type),
            str(row.get("done_day") or "").strip(),
            _sum_t1_t2(t1, t2),
            _reading(t1),
            _reading(t2),
            None,
        ])

    out = BytesIO()
    wb.save(out)
    return out.getvalue()
