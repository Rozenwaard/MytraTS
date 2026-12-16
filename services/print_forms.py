"""Печатные формы: реестры РКС/MytraGo и ведомость исполнителя."""
import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from services.reestr import _build_reestr_xlsx


def format_date(value: str | None) -> str:
    if not value:
        return ""
    raw = str(value).strip()
    try:
        return datetime.strptime(raw[:10], "%Y-%m-%d").strftime("%d.%m.%Y")
    except ValueError:
        return raw


def build_registry_xlsx(
    data_rows: list[dict],
    chief: str,
    reestr_date: str | None,
    reestr_number: str,
    customer: str,
    grid: str,
    task_report: str,
) -> bytes:
    """Реестр в том же виде, что и «Печать» в разделе «Реестры»."""
    return _build_reestr_xlsx(
        data_rows, chief, format_date(reestr_date), reestr_number,
        customer, grid, task_report,
    )


def build_vedomost_xlsx(rows: list[dict], executor: str, printed_at: str | None = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Ведомость"

    ws.page_setup.orientation = "landscape"
    ws.page_margins.left = 0.5 / 2.54
    ws.page_margins.right = 0.5 / 2.54
    ws.page_margins.top = 1 / 2.54
    ws.page_margins.bottom = 1 / 2.54
    ws.oddFooter.center.text = "Страница &P из &N"

    widths = {"A": 12, "B": 14, "C": 16, "D": 12, "E": 18, "F": 45, "G": 28, "H": 22}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width

    thin_border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin"),
    )
    header_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")

    printed = printed_at or datetime.now().strftime("%d.%m.%Y")
    ws.merge_cells("A1:H1")
    ws["A1"] = f"Ведомость работ: {executor}"
    ws["A1"].font = Font(bold=True, size=12)
    ws["A1"].alignment = Alignment(horizontal="center")

    ws.merge_cells("A2:H2")
    ws["A2"] = f"Дата печати: {printed}"
    ws["A2"].font = Font(size=9)
    ws["A2"].alignment = Alignment(horizontal="center")

    headers = [
        "Заказчик", "Вид задания", "Поручение", "Завершить",
        "Номер ТУ", "Адрес", "Потребитель", "Объект",
    ]
    for i, header in enumerate(headers, 1):
        cell = ws.cell(row=4, column=i, value=header)
        cell.font = Font(bold=True, size=9)
        cell.fill = header_fill
        cell.border = thin_border
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    data_row = 5
    if not rows:
        ws.merge_cells(start_row=data_row, start_column=1, end_row=data_row, end_column=8)
        cell = ws.cell(row=data_row, column=1, value="Нет работ в мобильных статусах")
        cell.font = Font(size=9)
        cell.alignment = Alignment(horizontal="center")
        cell.border = thin_border
    else:
        for item in sorted(rows, key=lambda r: str(r.get("address") or "").lower()):
            values = [
                item.get("customer") or "",
                item.get("task_type") or "",
                item.get("work_type") or "",
                item.get("due_date") or "",
                item.get("contract_number") or "",
                item.get("address") or "",
                item.get("consumer_name") or "",
                item.get("object_type") or "",
            ]
            for col, value in enumerate(values, 1):
                cell = ws.cell(row=data_row, column=col, value=value)
                cell.font = Font(size=9)
                cell.border = thin_border
                if col in (1, 2, 3, 4, 5):
                    cell.alignment = Alignment(horizontal="center", wrap_text=True)
                else:
                    cell.alignment = Alignment(wrap_text=True)
            data_row += 1

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output.read()
