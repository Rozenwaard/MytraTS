"""Выгрузка показаний РКС по юридическим лицам в форме «Срез показаний».

Форма повторяет шаблон «Отправка ... РКС.xlsx»: один лист, шапка в строках
4–5, данные с 7-й строки. Заполняем только текущие показания (колонка окончания
периода); начало периода, разность и энергию не заполняем.
"""
from __future__ import annotations

import re
from copy import copy
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

import openpyxl
from sqlalchemy import text

TEMPLATE = Path(__file__).resolve().parent / "templates" / "rks_readings_ul.xlsx"

READING_HEADERS = ("M5", "N5", "Q5", "R5", "U5", "V5", "Y5", "Z5")


def _number(value: Any) -> float | int | None:
    raw = str(value or "").strip().replace(" ", "").replace(",", ".")
    if not raw:
        return None
    try:
        number = float(raw)
    except ValueError:
        return None
    return int(number) if number.is_integer() else number


def _strip_house(value: str) -> str:
    raw = re.sub(r"\s+", " ", (value or "").strip())
    raw = re.sub(r"^(?:д\.?|дом)\s*", "", raw, flags=re.I)
    raw = re.split(r"\s+кад\.?\s*№?", raw, maxsplit=1, flags=re.I)[0].strip(" ,")
    return raw


def _is_house(value: str) -> bool:
    if not value:
        return False
    if re.fullmatch(r"\d+[а-яa-z]?(?:[/-]\d+[а-яa-z]?)?", value, flags=re.I):
        return True
    return bool(re.match(r"^(?:уч\.?|участок|земельный участок)\s", value, flags=re.I))


def parse_yl_address(address: str) -> dict[str, str]:
    """Раскладывает адрес ЮЛ по колонкам Г–Ж; хвост объекта отбрасываем."""
    parts = [re.sub(r"\s+", " ", item).strip(" ,") for item in (address or "").split(",")]
    parts = [item for item in parts if item and item != "."]
    clean: list[str] = []
    for item in parts:
        low = item.lower()
        if low in ("ло", "ленинградская область", "ленинградская обл", "обл ленинградская", "обл. ленинградская"):
            continue
        if "район" in low or low.startswith("р-н") or low.startswith("район"):
            continue
        clean.append(item)
    if not clean:
        return {"settlement": "", "street": "", "house": "", "corpus": ""}

    settlement = clean.pop(0)
    if (clean and re.match(r"^(?:г\.?п\.?|гп\.?|п\.?г\.?)\.?\s*", settlement, flags=re.I)
            and re.match(r"^п\s+\S", clean[0], flags=re.I)):
        settlement = clean.pop(0)

    street = ""
    if clean:
        if clean[0] == "-":
            clean.pop(0)
        else:
            street = clean.pop(0)
            if clean and re.fullmatch(
                r"(?:ул\.?|улица|пр\.?|пр-кт|проспект|ш\.?|шоссе|пер\.?|переулок|"
                r"проезд|пр-д|наб\.?|набережная|бульвар|б-р|пл\.?|площадь)\s*",
                clean[0], flags=re.I,
            ):
                street = f"{street} {clean.pop(0)}".strip()

    house = ""
    corpus = ""
    if clean and _is_house(_strip_house(clean[0])):
        house = _strip_house(clean.pop(0))
    elif not street and clean and clean[0].lower().startswith("между "):
        street = clean.pop(0)
    while clean:
        item = clean.pop(0)
        if re.match(r"^(?:корп\.?|корпус|лит\.?|литера|стр\.?|строение)\s", item, flags=re.I):
            corpus = re.sub(r"\s+", " ", item).strip()
            break
    return {"settlement": settlement, "street": street, "house": house, "corpus": corpus}


_RKS_UL_SQL = """
SELECT t.task_number,
       COALESCE(NULLIF(c.energy_object_code, ''), c.contract_number, '') AS account,
       p.address, p.meter_serial, p.meter_model,
       p.transformation_coefficient,
       r.instrumental_coefficient,
       r.t1, r.t2, r.t3,
       COALESCE(r.done_day, substr(r.submitted_at, 1, 10)) AS done_day
FROM rks_task t
JOIN rks_consumer_point p ON p.id = t.point_id
JOIN rks_consumer c ON c.id = p.consumer_id
JOIN rks_mobile_reports r ON r.rowid = (
    SELECT r2.rowid FROM rks_mobile_reports r2
    WHERE r2.task_number = t.task_number
    ORDER BY r2.submitted_at DESC, r2.rowid DESC LIMIT 1
)
WHERE t.status IN ('Выполнено', 'Отправлено')
  AND c.fl_yul = 'ЮЛ'
  AND COALESCE(r.done_day, substr(r.submitted_at, 1, 10)) BETWEEN :date_from AND :date_to
  AND (COALESCE(TRIM(r.t1), '') <> '' OR COALESCE(TRIM(r.t2), '') <> ''
       OR COALESCE(TRIM(r.t3), '') <> '')
ORDER BY account, p.meter_serial, t.task_number
"""


async def fetch_rks_ul_readings(sand_session, date_from: date, date_to: date) -> list[dict[str, Any]]:
    rows = (await sand_session.execute(text(_RKS_UL_SQL), {
        "date_from": date_from.isoformat(), "date_to": date_to.isoformat(),
    })).mappings().all()
    return [dict(row) for row in rows]


def _copy_row_style(ws, source_row: int, target_row: int) -> None:
    for col in range(1, 29):
        src = ws.cell(row=source_row, column=col)
        dst = ws.cell(row=target_row, column=col)
        dst.font = copy(src.font)
        dst.fill = copy(src.fill)
        dst.border = copy(src.border)
        dst.alignment = copy(src.alignment)
        dst.number_format = src.number_format
        dst.protection = copy(src.protection)


def build_rks_ul_readings_xlsx(
    rows: list[dict[str, Any]], date_from: date, date_to: date,
) -> bytes:
    wb = openpyxl.load_workbook(TEMPLATE)
    ws = wb.worksheets[0]
    title = "Срез показаний счетчика с коэффициентами за период"
    period = f"{date_from:%d.%m.%Y} - {date_to:%d.%m.%Y}"
    ws["A2"] = f"{title} {period}"
    for cell_ref in READING_HEADERS:
        ws[cell_ref] = ("Показания на "
                        + (f"{date_from:%d.%m.%Y}" if cell_ref in ("M5", "Q5", "U5", "Y5")
                           else f"{date_to:%d.%m.%Y}"))

    for row_idx, row in enumerate(rows, start=7):
        if row_idx > 7:
            _copy_row_style(ws, 7, row_idx)
        parsed = parse_yl_address(row.get("address") or "")
        t1, t2, t3 = _number(row.get("t1")), _number(row.get("t2")), _number(row.get("t3"))
        total = None
        if any(value is not None for value in (t1, t2, t3)):
            total = sum(value or 0 for value in (t1, t2, t3))
        coeff = (_number(row.get("transformation_coefficient"))
                 or _number(row.get("instrumental_coefficient")) or 1)
        values = [
            "!Общий",
            f"Энергомера\\{row.get('meter_serial') or ''} - (A+)",
            row.get("meter_serial") or "",
            1,
            coeff,
            row.get("account") or "",
            parsed["settlement"],
            parsed["street"],
            parsed["house"],
            parsed["corpus"],
            None,
            "ЮЛ",
            None,
            total,
            None,
            None,
            None,
            t1,
            None,
            None,
            None,
            t2,
            None,
            None,
            None,
            t3,
            None,
            None,
        ]
        for col, value in enumerate(values, start=1):
            ws.cell(row=row_idx, column=col).value = value

    out = BytesIO()
    wb.save(out)
    return out.getvalue()
