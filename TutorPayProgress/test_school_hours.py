import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from openpyxl import load_workbook

from tutor_calendar.week_window import MOSCOW, save_school_hours, school_period, school_rows


class SchoolHoursTest(unittest.TestCase):
    def test_halves(self):
        for year, month, last in [(2026, 2, 28), (2028, 2, 29), (2026, 11, 30), (2026, 12, 31)]:
            self.assertEqual(school_period(year, month, False),
                             (date(year, month, 1), date(year, month, 15)))
            self.assertEqual(school_period(year, month, True),
                             (date(year, month, 16), date(year, month, last)))

    def test_selection(self):
        now = datetime(2026, 11, 15, 12, tzinfo=MOSCOW)

        def lesson(source, status, hour=10):
            start = now.replace(hour=hour)
            return SimpleNamespace(source=source, calendar_status=status, title="Ученик",
                                   start=start, end=start + timedelta(minutes=90))

        rows = school_rows([lesson("Авито", "Проведено"), lesson("UNEXT", "Проведено"),
                            lesson("Мефодий", None), lesson("UNEXT", "Отменено"),
                            lesson("Мефодий", "Платная отмена"), lesson("UNEXT", "Запланировано"),
                            lesson("Мефодий", None, 13)], now)
        self.assertEqual([row["included"] for row in rows], [True, True, False, False, False, False])
        self.assertEqual(sum(row["minutes"] for row in rows if row["included"]), 180)

    def test_excel_preserves_current_selection_and_totals(self):
        start = datetime(2028, 2, 16, 10, 30, tzinfo=MOSCOW)
        lessons = [
            SimpleNamespace(title=title, source=school, start=start + timedelta(days=index),
                            end=start + timedelta(days=index, minutes=minutes), calendar_status=status)
            for index, (title, school, minutes, status) in enumerate((
                ("Ученик 1 (UNEXT, ЕГЭ Инфа)", "UNEXT", 60, None),
                ("Ученик 2 — UNEXT — инфа ЕГЭ", "UNEXT", 45, "Проведено"),
                ("Мефодий: Анна-Мария — ЕГЭ информатика", "Мефодий", 90, "Проведено"),
            ))
        ]
        rows = school_rows(lessons, start + timedelta(days=3))
        rows[1]["included"] = False
        with TemporaryDirectory() as directory:
            path = Path(directory) / "Сверка часов.xlsx"
            save_school_hours(path, *school_period(2028, 2, True), rows, "Неполное локальное расписание.")
            book = load_workbook(path, read_only=True, data_only=True)
            try:
                details = list(book["Занятия"].values)[1:]
                totals = list(book["Итоги"].values)
                self.assertEqual(details, [
                    (datetime(2028, 2, 16), "Ученик 1", time(10, 30), "UNEXT", 60, "Без отметки", "Да"),
                    (datetime(2028, 2, 17), "Ученик 2", time(10, 30), "UNEXT", 45, "Проведено", "Нет"),
                    (datetime(2028, 2, 18), "Анна-Мария", time(10, 30), "Мефодий", 90, "Проведено", "Да"),
                ])
                self.assertEqual(totals[1:3], [("UNEXT", 60, 1.33), ("Мефодий", 90, 2)])
                self.assertEqual(totals[-2][:2], ("Период", "16.02.2028 – 29.02.2028"))
                self.assertEqual(totals[-1][:2], ("Источник", "Неполное локальное расписание."))
            finally:
                book.close()
