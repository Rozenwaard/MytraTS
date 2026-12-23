"""Выгрузка «25»: выполненные задания MytraGo + РКС за текущий месяц.

Кнопка в MytraGo → Задания доступна только администраторам. В отчёт идут
задания со статусами «Выполнено»/«Отправлено», без заданий с недопуском,
за период с 1-го числа текущего месяца по дату выгрузки включительно.
"""
from __future__ import annotations

from datetime import date
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import text

COLUMNS: tuple[tuple[str, str], ...] = (
    ("customer", "Заказчик"),
    ("grid", "Сеть"),
    ("basis", "Основание"),
    ("task_number", "Номер задания"),
    ("task_type", "Тип задания"),
    ("work_type", "Поручение"),
    ("task_date", "Дата задания"),
    ("fl_yul", "Тип потребителя"),
    ("object_type", "Объект"),
    ("energy_object_code", "Номер ЭО"),
    ("address", "Адрес"),
    ("meter_model", "Модель ПУ"),
    ("meter_serial", "Номер ПУ"),
    ("done_day", "Дата работ"),
    ("task_report", "Работа в отчёте"),
    ("t1", "Показание Т1"),
    ("t2", "Показание Т2"),
    ("t3", "Показание Т3"),
    ("violations", "Нарушения"),
    ("reestr_number", "Номер реестра"),
    ("reestr_date", "Дата реестра"),
    ("source", "Источник"),
)

_LATEST_REPORT_JOIN = """
JOIN rks_mobile_reports r ON r.rowid = (
    SELECT r2.rowid
    FROM rks_mobile_reports r2
    WHERE r2.task_number = {alias}.task_number
    ORDER BY r2.submitted_at DESC, r2.rowid DESC
    LIMIT 1
)
"""

_NO_NEDOPUSK = """
AND NOT EXISTS (
    SELECT 1 FROM rks_mobile_reports nr
    WHERE nr.task_number = {alias}.task_number AND nr.result = 'недопуск'
)
"""

_RKS_SQL = """
SELECT
    COALESCE(NULLIF(t.customer, ''), 'РЛЭ') AS customer,
    COALESCE(NULLIF(t.grid, ''), CASE WHEN t.upload_id IS NULL THEN 'СЭС' ELSE '' END) AS grid,
    COALESCE(t.letter_number, '') AS basis,
    t.task_number AS task_number,
    COALESCE(t.task_type, '') AS task_type,
    COALESCE(t.work_type, '') AS work_type,
    substr(t.created_at, 1, 10) AS task_date,
    COALESCE(c.fl_yul, '') AS fl_yul,
    COALESCE(p.object_type, '') AS object_type,
    COALESCE(NULLIF(c.energy_object_code, ''), c.contract_number, '') AS energy_object_code,
    COALESCE(p.address, '') AS address,
    COALESCE(p.meter_model, '') AS meter_model,
    COALESCE(p.meter_serial, '') AS meter_serial,
    COALESCE(r.done_day, substr(r.submitted_at, 1, 10), '') AS done_day,
    COALESCE(r.task_report, '') AS task_report,
    COALESCE(r.t1, '') AS t1,
    COALESCE(r.t2, '') AS t2,
    COALESCE(r.t3, '') AS t3,
    COALESCE(r.violations, '') AS violations,
    COALESCE(t.reestr_number, '') AS reestr_number,
    COALESCE(t.reestr_date, '') AS reestr_date,
    'РКС' AS source
FROM rks_task t
JOIN rks_consumer_point p ON p.id = t.point_id
JOIN rks_consumer c ON c.id = p.consumer_id
""" + _LATEST_REPORT_JOIN.format(alias="t") + """
WHERE t.status IN ('Выполнено', 'Отправлено')
  AND COALESCE(r.done_day, substr(r.submitted_at, 1, 10)) BETWEEN :date_from AND :date_to
""" + _NO_NEDOPUSK.format(alias="t") + """
"""

_OWN_SQL = """
SELECT
    COALESCE(NULLIF(o.customer, ''), 'РЛЭ') AS customer,
    COALESCE(o.grid, '') AS grid,
    COALESCE(NULLIF(o.basis, ''), o.note, '') AS basis,
    o.task_number AS task_number,
    COALESCE(o.task_type, '') AS task_type,
    COALESCE(o.work_type, '') AS work_type,
    substr(o.created_at, 1, 10) AS task_date,
    COALESCE(o.fl_yul, '') AS fl_yul,
    COALESCE(o.object_type, '') AS object_type,
    COALESCE(o.contract_number, '') AS energy_object_code,
    COALESCE(o.address, '') AS address,
    COALESCE(o.meter_model, '') AS meter_model,
    COALESCE(o.meter_serial, '') AS meter_serial,
    COALESCE(r.done_day, substr(r.submitted_at, 1, 10), '') AS done_day,
    COALESCE(r.task_report, '') AS task_report,
    COALESCE(r.t1, '') AS t1,
    COALESCE(r.t2, '') AS t2,
    COALESCE(r.t3, '') AS t3,
    COALESCE(r.violations, '') AS violations,
    COALESCE(o.reestr_number, '') AS reestr_number,
    COALESCE(o.reestr_date, '') AS reestr_date,
    'MytraGo' AS source
FROM owntask o
""" + _LATEST_REPORT_JOIN.format(alias="o") + """
WHERE o.status IN ('Выполнено', 'Отправлено')
  AND COALESCE(r.done_day, substr(r.submitted_at, 1, 10)) BETWEEN :date_from AND :date_to
""" + _NO_NEDOPUSK.format(alias="o") + """
"""


def report_filename(date_from: date, date_to: date) -> str:
    return f"25_РКС_MytraGo_{date_from.isoformat()}_{date_to.isoformat()}.xlsx"


def build_report_xlsx(rows: list[dict[str, Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "25"
    ws.append([label for _, label in COLUMNS])
    fill = PatternFill("solid", fgColor="D9E2F3")
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    for row in rows:
        ws.append([row.get(key, "") for key, _ in COLUMNS])

    widths = {
        "A": 12, "B": 10, "C": 28, "D": 14, "E": 14, "F": 26, "G": 13,
        "H": 14, "I": 28, "J": 18, "K": 56, "L": 30, "M": 24, "N": 13,
        "O": 28, "P": 14, "Q": 14, "R": 14, "S": 34, "T": 16, "U": 14,
        "V": 11,
    }
    for col, width in widths.items():
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    out = BytesIO()
    wb.save(out)
    return out.getvalue()


async def fetch_report_rows(
    sand_session,
    date_from: date,
    date_to: date,
) -> list[dict[str, Any]]:
    params = {"date_from": date_from.isoformat(), "date_to": date_to.isoformat()}
    rks_rows = (await sand_session.execute(text(_RKS_SQL), params)).mappings().all()
    own_rows = (await sand_session.execute(text(_OWN_SQL), params)).mappings().all()
    rows = [dict(r) for r in rks_rows]
    rows.extend(dict(r) for r in own_rows)
    rows.sort(key=lambda r: (
        0 if r.get("source") == "РКС" else 1,
        str(r.get("done_day") or ""),
        str(r.get("task_number") or ""),
    ))
    return rows
