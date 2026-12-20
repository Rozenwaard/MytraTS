"""Excel-выгрузка выполненных работ РКС.

Основной лист — регистрация + результат мобильного отчёта. Второй лист — фото
со ссылками. Ссылки строятся от текущего адреса приложения, чтобы файл можно
было открыть и скачать фото из того же браузера.
"""
from __future__ import annotations

from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font


COLUMNS: tuple[tuple[str, str], ...] = (
    ("request_number", "№ заявки"),
    ("letter_number", "Исх. письмо"),
    ("uploaded_at", "Дата загрузки"),
    ("source_format", "Формат"),
    ("source_filename", "Файл"),
    ("source_row", "Строка файла"),
    ("consumer_name", "Потребитель"),
    ("contract_number", "Договор / л/с"),
    ("energy_object_code", "№ ЭО"),
    ("fl_yul", "Тип"),
    ("address", "Адрес"),
    ("phone", "Телефон"),
    ("meter_model", "Модель ПУ"),
    ("phase", "Тип ПУ"),
    ("meter_serial", "№ ПУ"),
    ("work_type", "Вид работ"),
    ("work_type_raw", "Исходный вид услуги / задание"),
    ("task_text", "Комментарий"),
    ("task_number", "№ задания"),
    ("status", "Статус"),
    ("assignee", "Исполнитель"),
    ("done_day", "Дата работ"),
    ("result", "Результат"),
    ("violations", "Нарушения"),
    ("t1", "Показание Т1"),
    ("t2", "Показание Т2"),
    ("t3", "Показание Т3"),
    ("tariff_count", "Тарифов"),
    ("norm", "Норматив"),
    ("acts", "Акт"),
    ("instrumental_conclusion", "Инструментальная проверка"),
    ("meter_admission_result", "Допуск ПУ"),
    ("meter_rejection_reason", "Причина недопуска ПУ"),
    ("meter_serial_number", "№ ПУ по отчёту"),
    ("photo_count", "Фото, шт."),
)


def _photo_url(base_url: str, photo_id: int) -> str:
    return f"{base_url.rstrip('/')}/api/rks/photos/{photo_id}"


def build_rks_works_xlsx(
    rows: list[dict[str, Any]],
    photos_by_task: dict[str, list[dict[str, Any]]],
    base_url: str,
) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Работы"
    ws.append([label for _, label in COLUMNS])
    for cell in ws[1]:
        cell.font = Font(bold=True)

    for row in rows:
        item = dict(row)
        item["photo_count"] = len(photos_by_task.get(item.get("task_number") or "", []))
        ws.append([item.get(key) for key, _ in COLUMNS])

    widths = {
        "A": 16, "B": 18, "C": 19, "D": 9, "E": 28, "F": 12, "G": 38, "H": 16,
        "I": 15, "J": 8, "K": 46, "L": 24, "M": 30, "N": 8, "O": 22, "P": 24,
        "Q": 40, "R": 55, "S": 14, "T": 16, "U": 30, "V": 14, "W": 18, "X": 30,
        "Y": 14, "Z": 14, "AA": 14, "AB": 10, "AC": 20, "AD": 24, "AE": 26,
        "AF": 22, "AG": 28, "AH": 22, "AI": 12,
    }
    for col, width in widths.items():
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"

    photo_ws = wb.create_sheet("Фото")
    photo_ws.append(["№ задания", "Тип фото", "Подпись", "Ссылка"])
    for cell in photo_ws[1]:
        cell.font = Font(bold=True)
    for task_number, photos in photos_by_task.items():
        for photo in photos:
            url = _photo_url(base_url, int(photo["id"]))
            photo_ws.append([task_number, photo.get("photo_type"), photo.get("caption"), url])
            cell = photo_ws.cell(row=photo_ws.max_row, column=4)
            cell.hyperlink = url
            cell.style = "Hyperlink"
    for col, width in {"A": 16, "B": 22, "C": 32, "D": 80}.items():
        photo_ws.column_dimensions[col].width = width
    photo_ws.freeze_panes = "A2"

    out = BytesIO()
    wb.save(out)
    return out.getvalue()
