from pathlib import Path
from shutil import copyfile
from tempfile import NamedTemporaryFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from .paths import DATA, MARKS

BOOK = MARKS / "tutorpay.xlsx"
PAID, UNPAID = "Оплачено", "Не оплачено"


def load_rows():
    if not BOOK.exists():
        original = MARKS / "avito_payments.xlsx"
        if not original.exists():
            original = DATA.parent.parent / "data" / "avito_payments.xlsx"
        if not original.exists():
            return {}
        MARKS.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(suffix=".xlsx", dir=MARKS, delete=False) as handle:
            temporary = Path(handle.name)
        try:
            copyfile(original, temporary)
            try:
                temporary.rename(BOOK)
            except FileExistsError:
                pass
        finally:
            temporary.unlink(missing_ok=True)
    book = load_workbook(BOOK, read_only=True)
    try:
        return {key: (start, name, status, amount) for start, name, status, key, amount in
                book["Занятия"].iter_rows(min_row=2, max_col=5, values_only=True) if key}
    finally:
        book.close()


def load_ledger():
    if not BOOK.exists():
        return []
    book = load_workbook(BOOK, read_only=True)
    try:
        return list(book["Привязки"].values) if "Привязки" in book else []
    finally:
        book.close()


def save_rows(rows, ledger=None):
    book = Workbook()
    sheet = book.active
    sheet.title = "Занятия"
    sheet.append(("Дата и время (МСК)", "Ученик / занятие", "Оплата", "ID события", "Сумма, ₽"))
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="24445C")
    for key, row in sorted(rows.items(), key=lambda item: item[1][0], reverse=True):
        start_value, name_value, status_value, amount_value = row
        sheet.append((start_value, name_value, status_value, key, amount_value))
        start, name, status, event_id, amount = sheet[sheet.max_row]
        amount.number_format = '#,##0.## "₽"' 
        start.number_format = "dd.mm.yyyy hh:mm"
        name.data_type = event_id.data_type = "s"
        status.fill = PatternFill("solid", fgColor="DCF2E5" if status.value == PAID else "FFF1D6")
    for column, width in zip("ABCE", (23, 55, 20, 16)):
        sheet.column_dimensions[column].width = width
    sheet.column_dimensions["D"].hidden = True
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = f"A1:E{sheet.max_row}"
    links = book.create_sheet("Привязки")
    links.sheet_state = "hidden"
    for record in load_ledger() if ledger is None else ledger:
        links.append(record)
        for cell in links[links.max_row]:
            cell.data_type = "s"
    MARKS.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(suffix=".xlsx", dir=BOOK.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        book.save(temporary)
        temporary.replace(BOOK)
    finally:
        temporary.unlink(missing_ok=True)


