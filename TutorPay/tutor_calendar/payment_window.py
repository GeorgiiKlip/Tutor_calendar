from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from os import startfile

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

from .app_window import run
from .icloud_calendar import MOSCOW, calendar_lessons, calendar_schedule, update_lesson_statuses
from .payments import BOOK, PAID, UNPAID, load_rows, save_rows


def complete_paid_lessons(selected, known_keys):
    days = selected.values()
    lessons = {lesson.key: lesson for lesson in calendar_schedule(min(days), max(days), known_keys)
               if lesson.avito and lesson.key in selected}
    failures = dict.fromkeys(selected.keys() - lessons.keys(), "Не все занятия найдены в iCloud.")
    changes = [(lesson, "Проведено") for lesson in lessons.values()
               if lesson.calendar_status != "Проведено"]
    if changes:
        failures.update(update_lesson_statuses(changes, lambda _: None))
    return failures


class PaymentsController(QObject):
    changed = Signal()
    error = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.rows = load_rows()
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.today = datetime.now(MOSCOW).date()
        self._busy = False
        self._notice = ""

    @Property(str, constant=True)
    def first(self):
        return (self.today - timedelta(days=365)).isoformat()

    @Property(str, constant=True)
    def last(self):
        return self.today.isoformat()

    @Property("QStringList", constant=True)
    def filters(self):
        return ["Все", PAID, UNPAID]

    @Property(bool, notify=changed)
    def busy(self):
        return self._busy

    @Property(str, notify=changed)
    def notice(self):
        return self._notice

    @Property("QVariantList", notify=changed)
    def entries(self):
        return [
            {"key": key, "date": start.strftime("%d.%m.%Y %H:%M"), "name": name,
             "payment": payment, "amount": "" if amount is None else f"{amount:g}"}
            for key, (start, name, payment, amount) in sorted(
                self.rows.items(), key=lambda item: item[1][0], reverse=True
            )
        ]

    def commit(self, rows):
        try:
            save_rows(rows)
        except PermissionError:
            self.error.emit("Excel", "Закройте книгу в Excel и повторите действие.")
            return False
        except (OSError, ValueError) as error:
            self.error.emit("Сохранение", str(error))
            return False
        self.rows = rows
        return True

    @Slot(str, str)
    def sync(self, first, last):
        if self._busy:
            return
        try:
            first, last = map(date.fromisoformat, (first, last))
            if first > last:
                raise ValueError
        except ValueError:
            self.error.emit("Период", "Укажите даты в формате ГГГГ-ММ-ДД по возрастанию.")
            return
        self._busy = True
        self._notice = "Загружаю занятия из iCloud…"
        self.changed.emit()
        keys = set(self.rows)
        future = self.worker.submit(lambda: list(calendar_lessons(first, last, keys)))
        QTimer.singleShot(150, lambda: self.finish_sync(future))

    def finish_sync(self, future):
        if not future.done():
            QTimer.singleShot(150, lambda: self.finish_sync(future))
            return
        self._busy = False
        self._notice = ""
        try:
            lessons = future.result()
            if not lessons:
                self._notice = "В выбранном периоде занятия с Авито не найдены."
            else:
                rows = load_rows()
                for key, name, start, amount in lessons:
                    payment = rows.get(key, (None, None, UNPAID))[2]
                    rows[key] = (start, name, payment, amount)
                if self.commit(rows):
                    self._notice = f"Получено из календаря: {len(lessons)}"
        except Exception as error:
            self.error.emit("Синхронизация", str(error))
        self.changed.emit()

    @Slot("QStringList", bool)
    def mark(self, keys, paid):
        if self._busy:
            return
        selected = {}
        try:
            rows = load_rows()
            for key in keys:
                if key in rows:
                    start, name, _, amount = rows[key]
                    rows[key] = (start, name, PAID if paid else UNPAID, amount)
                    selected[key] = start.date()
        except (OSError, ValueError) as error:
            self.error.emit("Excel", str(error))
            return
        if not selected or not self.commit(rows):
            return
        if not paid:
            self._notice = ""
            self.changed.emit()
            return
        self._busy = True
        self._notice = "Сохраняю статусы занятий в iCloud…"
        self.changed.emit()
        future = self.worker.submit(complete_paid_lessons, selected, set(rows))
        QTimer.singleShot(100, lambda: self.finish_mark(future, len(selected)))

    def finish_mark(self, future, total):
        if not future.done():
            QTimer.singleShot(100, lambda: self.finish_mark(future, total))
            return
        self._busy = False
        saved = 0
        try:
            failures = future.result()
            saved = total - len(failures)
            if failures:
                self.error.emit("Статусы занятий", str(next(iter(failures.values()))))
        except Exception as error:
            self.error.emit("Статусы занятий", str(error))
        self._notice = f"Оплата отмечена. Статус «Проведено» в iCloud: {saved} из {total}."
        self.changed.emit()

    @Slot()
    def openExcel(self):
        try:
            startfile(BOOK)
        except FileNotFoundError:
            self.error.emit("Excel", "Журнал появится после первой успешной синхронизации.")
        except OSError as error:
            self.error.emit("Excel", str(error))


if __name__ == "__main__":
    raise SystemExit(run("Payments.qml", "payments", PaymentsController))
