from .progress import Progress
import logging
import threading
from . import schedule_cache, holst
import json
import os
import re
from pathlib import Path
from math import ceil
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timedelta
from queue import Empty, SimpleQueue
from sqlite3 import Error as DatabaseError
from tempfile import NamedTemporaryFile
from urllib.parse import quote

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from PySide6.QtCore import QProcess, QObject, Property, QSettings, QStandardPaths, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication
from .call_links import call_directory, match_call, save_binding, save_homework, title_key
from .icloud_calendar import (
    MOSCOW, calendar_schedule, load_account, save_account,
    update_lesson_statuses,
)
from .payments import BOOK, PAID, UNPAID, load_rows, save_rows
from .payments import load_ledger
from .income import fetch_income, suggest, split_options
from .lesson_notes import STATUSES, load_notes, save_note_text
from .reports.settings import STUDENT_NAMES
from .reports.status import load_reports, save_report, unmark_report

STATUS_COLORS = {
    "": "#738397",
    "Запланировано": "#3779d3",
    "Проведено": "#29845a",
    "Отменено": "#d44b50",
    "Платная отмена": "#8a5ac5",
}
STATUS_LABELS = {
    "Запланировано": "Будущее занятие",
    "Проведено": "Занятие проведено",
    PAID: PAID,
    "Отменено": "Отмена",
    "Платная отмена": "Платная отмена",
}


def adjacent_month(day, direction):
    year, month = divmod(day.year * 12 + day.month - 1 + direction, 12)
    return day.replace(year=year, month=month + 1,
                       day=min(day.day, monthrange(year, month + 1)[1]))


def week_bounds(first, last):
    return first - timedelta(days=first.weekday()), last + timedelta(days=6 - last.weekday())


def school_period(year, month, second):
    return (date(year, month, 16 if second else 1),
            date(year, month, monthrange(year, month)[1] if second else 15))


SCHOOLS = ("UNEXT", "Мефодий")
SCHOOL_TITLE_TAGS = re.compile(
    r"\b(?:UNEXT|Мефодий|ЕГЭ[\s./–—-]+инф(?:а|орматика)|инф(?:а|орматика)[\s./–—-]+ЕГЭ)\b",
    re.I,
)


def school_student_name(title):
    name = SCHOOL_TITLE_TAGS.sub("", STUDENT_NAMES.get(title, title))
    name = re.sub(r"\([\s,./–—-]*\)|\[[\s,./–—-]*\]", "", name)
    return " ".join(name.split()).strip(" -–—.,:;·/|") or "Без имени"


def school_rows(lessons, now):
    rows = []
    for lesson in sorted(lessons, key=lambda item: item.start):
        if lesson.source not in SCHOOLS:
            continue
        minutes = int((lesson.end - lesson.start).total_seconds() // 60)
        if minutes <= 0:
            continue
        status = lesson.calendar_status
        checked = status == "Проведено" or (not status and lesson.end <= now)
        student = school_student_name(lesson.title)
        rows.append(dict(school=lesson.source, minutes=minutes, included=checked,
                         start=lesson.start.isoformat(), student=student,
                         label=f"{lesson.start:%d.%m %H:%M}   {lesson.source} · {student}",
                         status=status or "Без отметки"))
    return rows


def save_school_hours(path, first, last, rows, source_note=""):
    book = Workbook()
    lessons = book.active
    lessons.title = "Занятия"
    lessons.append(("Дата", "Ученик", "Время", "Школа", "Минуты", "Статус", "Учтено"))
    totals = dict.fromkeys(SCHOOLS, 0)
    for row in rows:
        start = datetime.fromisoformat(row["start"])
        lessons.append((start.date(), row["student"], start.time(), row["school"], row["minutes"], row["status"],
                        "Да" if row["included"] else "Нет"))
        day, student, time, school, _, status, _ = lessons[lessons.max_row]
        day.number_format = "dd.mm.yyyy"
        time.number_format = "hh:mm"
        student.data_type = school.data_type = status.data_type = "s"
        if row["included"]:
            totals[row["school"]] += row["minutes"]
    lessons.freeze_panes = "B2"
    lessons.auto_filter.ref = lessons.dimensions

    summary = book.create_sheet("Итоги")
    summary.append(("Школа", "Учтено, мин", "Академические часы"))
    for school, minutes in totals.items():
        summary.append((school, minutes, (minutes * 100 // 45) / 100))
        summary.cell(summary.max_row, 3).number_format = "0.00"
    summary.append(())
    summary.append(("Период", f"{first:%d.%m.%Y} – {last:%d.%m.%Y}"))
    if source_note:
        row = summary.max_row + 1
        summary.append(("Источник", source_note))
        summary.merge_cells(start_row=row, start_column=2, end_row=row, end_column=3)
        summary.cell(row, 2).alignment = Alignment(wrap_text=True, vertical="center")
        summary.row_dimensions[row].height = 48

    for sheet, widths in ((lessons, (15, 36, 12, 16, 12, 24, 12)), (summary, (16, 28, 26))):
        for cell, width in zip(sheet[1], widths):
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="24445C")
            sheet.column_dimensions[cell.column_letter].width = width

    with NamedTemporaryFile(suffix=".xlsx", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        book.save(temporary)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


from .salary import load_statement, save_statement, summarize


from .assistant import Assistant


def key_for_chat(url):
    from hashlib import sha256
    return sha256(url.encode()).hexdigest()


class CalendarController(QObject):
    @Property(QObject, constant=True)
    def assistant(self):
        return self._assistant

    salaryReady = Signal(int, int, "QVariantMap", str)
    schoolReady = Signal("QVariantList", str, str)

    @Slot(int, int, bool, bool)
    def requestSchoolHours(self, year, month, second, local_only):
        first, last = school_period(year, month, second)
        days = list(schedule_cache.days_between(first, last))
        local = {}
        if self.loaded_period:
            start, end = self.loaded_period
            local = {day: self.schedule.get(day, ()) for day in days if start <= day <= end}
        if len(local) != len(days):
            try:
                cached = schedule_cache.read_days(self.cache_email, first, last)
                local = cached | local
            except (DatabaseError, OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
                logging.warning("Не удалось прочитать кэш расписания", exc_info=True)
        missing = [day for day in days if day not in local]
        if local_only or not missing:
            self.finish_school_hours(days, local)
            return
        if self.loading_schedule:
            QTimer.singleShot(150, lambda: self.requestSchoolHours(year, month, second, local_only))
            return

        periods = []
        start = end = missing[0]
        for day in missing[1:]:
            if day - end > timedelta(days=1):
                periods.append((start, end))
                start = day
            end = day
        periods.append((start, end))
        keys = set(self.rows) | set(self.lesson_notes) | set(self.reports)
        email = self.cache_email
        self.school_fetching = True

        def fetch():
            saved = []
            error = ""
            for start, end in periods:
                try:
                    lessons = list(calendar_schedule(start, end, keys))
                except Exception as exc:
                    error = str(exc) or type(exc).__name__
                    break
                schedule = {day: [] for day in schedule_cache.days_between(start, end)}
                for lesson in lessons:
                    schedule[lesson.start.date()].append(lesson)
                saved.append((start, end, schedule))
            return saved, error

        future = self.worker.submit(fetch)

        def finish():
            if not future.done():
                QTimer.singleShot(150, finish)
                return
            self.school_fetching = False
            if self.cache_email != email:
                self.schoolReady.emit([], "Аккаунт iCloud изменился. Сформируйте сверку заново.", "")
                return
            try:
                saved, error = future.result()
            except Exception as exc:
                self.finish_school_hours(days, local, error=str(exc) or type(exc).__name__)
                return
            for start, end, schedule in saved:
                self.cache_schedule(start, end, schedule)
                local.update(schedule)
            self.finish_school_hours(days, local, fetched=bool(saved), error=error)

        finish()

    def finish_school_hours(self, days, schedule, fetched=False, error=""):
        if not schedule:
            message = (f"Не удалось загрузить расписание из iCloud. {error}" if error
                       else "За этот период нет локального расписания.")
            self.schoolReady.emit([], message, "")
            return
        missing = [f"{day:%d.%m}" for day in days if day not in schedule]
        if missing:
            note = "Неполное расписание. Даты без данных — " + ", ".join(missing)
            if error:
                note += ". Не удалось загрузить их из iCloud."
        else:
            note = ("Недостающие дни загружены из iCloud."
                    if fetched else "Локальное расписание за весь выбранный период.")
        lessons = (lesson for day in days for lesson in schedule.get(day, ()))
        pending = {key: status for key, (_, status) in self.pending_statuses.items()}
        selected = (replace(lesson, calendar_status=pending[lesson.key])
                    if lesson.key in pending else lesson for lesson in lessons)
        self.schoolReady.emit(school_rows(selected, datetime.now(MOSCOW)), "", note)

    @Slot(str)
    def copySchoolHours(self, summary):
        QGuiApplication.clipboard().setText(summary)

    @Slot(int, int, bool, result=QUrl)
    def schoolHoursExportUrl(self, year, month, second):
        first, last = school_period(year, month, second)
        directory = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        path = Path(directory) / f"Сверка часов {first:%Y-%m-%d} – {last:%d}.xlsx"
        return QUrl.fromLocalFile(str(path))

    @Slot(QUrl, int, int, bool, "QVariantList", str, result=str)
    def exportSchoolHours(self, url, year, month, second, rows, source_note):
        if not url.isLocalFile():
            return "Выберите локальный файл для сохранения."
        path = Path(url.toLocalFile())
        first, last = school_period(year, month, second)
        try:
            save_school_hours(path, first, last, rows, source_note)
        except (OSError, ValueError) as error:
            return f"Не удалось сохранить Excel: {error}"
        return ""

    @Slot("QStringList")
    def copySalaryDates(self, dates):
        QGuiApplication.clipboard().setText("\n".join(sorted(dates)))

    @Slot(int, int, str, str, int, result=int)
    def transferCount(self, year, month, name, initiator, delta):
        if initiator not in ("teacher", "student") or delta not in (-1, 0, 1):
            return -1
        key = f"transfers/{year}-{month:02}/{name.encode().hex()}/{initiator}"
        value = max(0, self.settings.value(key, 0, type=int) + delta)
        if delta:
            self.settings.setValue(key, value)
            self.settings.sync()
            if self.settings.status() != QSettings.Status.NoError:
                self.error.emit("Переносы", "Не удалось сохранить счётчик.")
                return -1
        return value

    @Slot(int, int)
    @Slot(int, int, bool)
    def requestSalary(self, year, month, refresh=False):
        first = datetime(year, month, 1).date()
        last = first.replace(day=monthrange(year, month)[1])
        archived = first < datetime.now(MOSCOW).date().replace(day=1)
        if archived and not refresh:
            try:
                saved = load_statement(first)
            except (OSError, ValueError) as error:
                self.salaryReady.emit(year, month, {}, f"Не удалось прочитать ведомость: {error}")
                return
            if saved is not None:
                self.salaryReady.emit(year, month, saved, "")
                return
        if first in self.salary_requests:
            return
        if not archived and not refresh and self.loaded_period and self.loaded_period[0] <= first and last <= self.loaded_period[1]:
            lessons = (item for day, entries in self.schedule.items()
                       if first <= day <= last for item in entries)
            self.salaryReady.emit(year, month, summarize(lessons), "")
            return
        keys = set(self.rows) | set(self.lesson_notes) | set(self.reports)
        future = self.worker.submit(lambda: summarize(calendar_schedule(first, last, keys)))
        self.salary_requests.add(first)

        def finish():
            if not future.done():
                QTimer.singleShot(150, finish)
                return
            self.salary_requests.discard(first)
            try:
                result = future.result()
                if archived:
                    result["savedAt"] = datetime.now(MOSCOW).strftime("%d.%m.%Y %H:%M")
                    save_statement(first, result)
            except Exception as error:
                self.salaryReady.emit(year, month, {}, str(error))
                return
            self.salaryReady.emit(year, month, result, "")

        finish()
    changed = Signal()
    noticeChanged = Signal()
    appearanceChanged = Signal()
    error = Signal(str, str)
    closeReady = Signal()

    def __init__(self):
        super().__init__()
        today = datetime.now(MOSCOW).date()
        self.monday = today - timedelta(days=today.weekday())
        self.rows = load_rows()
        self.transfers = {}
        self.review = []
        self.bank_message = "Ожидаю загрузки расписания"
        self.bank_busy = False
        self.bank_timer = QTimer(self)
        self.bank_timer.timeout.connect(self.syncIncome)
        self.bank_timer.start(900000)
        self.schedule = {}
        self.loaded_period = None
        self.salary_requests = set()
        self.worker = ThreadPoolExecutor(max_workers=1)
        self._holst_pool = ThreadPoolExecutor(max_workers=3)
        self._holst_jobs = {}
        self._png_pages = []
        self._telegram_files = []
        self.pasteFinished.connect(self.pasteResult)
        self._png_state = {}
        self._assistant = Assistant(self)
        self.reports = load_reports()
        self.lesson_notes = load_notes()
        self.pending_statuses = {}
        self.automatic_statuses = set()
        self.saving_statuses = False
        self.save_progress = (0, 0)
        self.loading_schedule = False
        self.school_fetching = False
        self.deferred_edge = 0
        self.reload_call_directory()
        self.report_results = SimpleQueue()
        self.report_timer = QTimer(self)
        self.report_timer.timeout.connect(self.check_report)
        self.report_timer.start(250)
        self.settings = QSettings()
        self._appearance = self.settings.value("calendar/appearance", "week", type=str)
        self._notice = ""
        self.restore_schedule()
        self._progress = Progress(self)
        self._progress.warning.connect(lambda msg: self.error.emit("Прогресс",msg))
        self.updateProgress()
        self.render()

    @Property(QObject, constant=True)
    def progress(self):
        return self._progress

    def updateProgress(self, key=None):
        try:
            self._progress.sync(key)
        except Exception as exc:
            self.error.emit("Прогресс", str(exc))

    def restore_schedule(self):
        self.cached = False
        self.cache_email = self.accountEmail()
        try:
            snapshot = schedule_cache.read(self.cache_email, datetime.now(MOSCOW).date())
            if snapshot is not None:
                self.loaded_period, self.schedule = snapshot
                self.cached = True
        except (DatabaseError, OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
            logging.warning("Не удалось прочитать кэш расписания", exc_info=True)

    def cache_schedule(self, first, last, schedule):
        try:
            schedule_cache.write(self.cache_email, schedule, first, last)
        except (DatabaseError, OSError, ValueError, TypeError, AttributeError):
            logging.warning("Не удалось сохранить кэш расписания", exc_info=True)

    @Slot(int, result=bool)
    def canNavigate(self, days):
        if not self.loading_schedule and not self.cached:
            return True
        today = datetime.now(MOSCOW).date()
        target = self.monday + timedelta(days=days) if days else today - timedelta(days=today.weekday())
        return bool(self.loaded_period and self.loaded_period[0] <= target
                    and target + timedelta(days=6) <= self.loaded_period[1])

    @Property(str, notify=appearanceChanged)
    def appearance(self):
        return self._appearance if self._appearance == "journal" else "week"

    @Slot(str)
    def setAppearance(self, value):
        if value in ("week", "journal") and value != self._appearance:
            self._appearance = value
            self.settings.setValue("calendar/appearance", value)
            self.appearanceChanged.emit()

    def frame_size_overrides(self):
        saved = self.settings.value("holst/frameSizes", {})
        try:
            return holst.validate_frame_sizes(saved) if isinstance(saved, dict) else {}
        except ValueError:
            return {}

    @Slot(result="QVariantMap")
    def frameSizeSettings(self):
        return dict(saved=self.frame_size_overrides(), defaults=holst.DEFAULT_FRAME_SIZES,
                    minimums=holst.FRAME_SIZE_MINIMUMS)

    @Slot("QVariantMap", result=str)
    def saveFrameSizes(self, values):
        try:
            sizes = holst.validate_frame_sizes(values)
        except ValueError as exc:
            return str(exc)
        self.settings.setValue("holst/frameSizes", sizes)
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            return "Не удалось сохранить размеры в настройках."
        return ""

    @Property(str, notify=noticeChanged)
    def notice(self):
        return self._notice

    def set_notice(self, message):
        self._notice = message
        self.noticeChanged.emit()

    @Property("QVariantMap", notify=changed)
    def state(self):
        return self._state

    @Property("QStringList", constant=True)
    def statuses(self):
        return list(STATUSES)

    @Property("QVariantList", notify=changed)
    def rooms(self):
        return [{"label": label, "url": url} for label, url in self.calls]

    def render(self):
        today = datetime.now(MOSCOW).date()
        dates = [self.monday + timedelta(days=offset) for offset in range(7)]
        self.visible_lessons = {}
        entries = []
        for offset, day in enumerate(dates):
            day_entries = []
            for lesson in self.schedule.get(day, ()):
                self.visible_lessons[lesson.key] = lesson
                pending = self.pending_statuses.get(lesson.key)
                saved_status = lesson.calendar_status or ""
                status = pending[1] if pending else saved_status
                note, historical, _ = self.lesson_notes.get(lesson.key, ("", "", False))
                title_id = title_key(lesson.title)
                call = self.bindings[title_id] if title_id in self.bindings else match_call(lesson.title, self.calls)
                board, telegram = self.resources.get(title_id, ("", ""))
                start = lesson.start.hour * 60 + lesson.start.minute
                end = min(1440, start + (lesson.end - lesson.start).total_seconds() / 60)
                payment = self.rows.get(lesson.key, (None, None, UNPAID))[2]
                action = ("Оплата" if lesson.avito else "Отчёт" if lesson.mefodiy else "")
                done = payment == PAID if lesson.avito else lesson.key in self.reports
                group = "avito" if lesson.avito else "school" if lesson.mefodiy else "other"
                day_entries.append({
                    "key": lesson.key, "title": lesson.title, "day": offset,
                    "student": STUDENT_NAMES.get(lesson.title, lesson.title),
                    "source": lesson.source or "—", "group": group,
                    "statuses": list(STATUSES),
                    "action": action if status and status != "Запланировано" else "",
                    "actionDone": done,
                    "dateLabel": day.strftime("%d.%m"), "isToday": day == today,
                    "future": lesson.start > datetime.now(MOSCOW),
                    "weekStart": self.monday.strftime("%d.%m"),
                    "weekday": ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")[offset],
                    "date": day.strftime("%d.%m"), "time": f"{lesson.start:%H:%M}–{lesson.end:%H:%M}",
                    "start": start, "end": max(start + 1, end), "status": status,
                    "markerStatus": (f"{status} · ожидает сохранения" if pending else
                                     lesson.calendar_status_text or saved_status or "В календаре нет отметки"),
                    "color": STATUS_COLORS.get(status, STATUS_COLORS[""]),
                    "pending": bool(pending), "note": note,
                    "historical": STATUS_LABELS.get(historical, "") if historical != lesson.calendar_status else "",
                    "hasStatus": lesson.calendar_status is not None, "avito": lesson.avito,
                    "paid": payment == PAID, "payment": payment if lesson.avito else "",
                    "amount": "" if lesson.amount is None else f"{lesson.amount:g} ₽",
                    "mefodiy": lesson.mefodiy, "reported": lesson.key in self.reports,
                    "board": board, "telegram": telegram, "given": lesson.key in self.given,
                    "endsAt": lesson.end.timestamp() * 1000,
                    "call": call or "", "callable": bool(lesson.avito or lesson.mefodiy or lesson.tutoring or call),
                })
            self.assign_lanes(day_entries)
            entries.extend(day_entries)
        self._state = {
            "lessons": entries, "days": [day.strftime("%d.%m") for day in dates],
            "today": (today - self.monday).days,
            "period": f"{dates[0]:%d.%m} — {dates[-1]:%d.%m.%Y}",
            "firstHour": min((item["start"] // 60 for item in entries), default=8),
            "lastHour": max((ceil(item["end"] / 60) for item in entries), default=21),
        }
        if self.saving_statuses:
            self.show_save_progress()
        elif not self.loading_schedule:
            message = "Расписание ещё не загружено." if self.loaded_period is None else f"Занятий за неделю: {len(entries)}"
            if self.cached:
                message = "Показано сохранённое расписание. Для обновления нажмите «Обновить из iCloud»."
            self.set_notice(f"Ошибка чтения ссылок на звонки: {self.calls_error}" if self.calls_error else message)
        self.changed.emit()

    @staticmethod
    def assign_lanes(entries):
        ends, group = [], []
        for entry in entries:
            if ends and entry["start"] >= max(ends):
                for previous in group:
                    previous["lanes"] = len(ends)
                ends, group = [], []
            lane = next((index for index, end in enumerate(ends) if end <= entry["start"]), len(ends))
            if lane == len(ends):
                ends.append(entry["end"])
            else:
                ends[lane] = entry["end"]
            entry["lane"] = lane
            group.append(entry)
        for entry in group:
            entry["lanes"] = len(ends)

    @Property(bool, notify=changed)
    def loading(self):
        return self.loading_schedule

    @Property(bool, notify=changed)
    def saving(self):
        return self.saving_statuses

    @Property(int, notify=changed)
    def pendingCount(self):
        return len(self.pending_statuses)

    @Property("QStringList", notify=changed)
    def pendingDescriptions(self):
        return [f"{lesson.start:%d.%m %H:%M} · {lesson.title} · {status}"
                for lesson, status in sorted(self.pending_statuses.values(), key=lambda change: change[0].start)]

    @Slot()
    def saveStatuses(self):
        self.save_calendar_changes()

    @Slot()
    def saveAndClose(self):
        self.save_calendar_changes(self.closeReady.emit)

    @Slot()
    def discardStatuses(self):
        self.pending_statuses.clear()
        self.automatic_statuses.clear()
        self.changed.emit()

    @Slot(result=str)
    def accountEmail(self):
        try:
            return load_account()[0]
        except Exception:
            return ""

    @Slot(str, str, result=bool)
    def connectAccount(self, email, password):
        if self.loading_schedule or self.school_fetching or self.saving_statuses or self.pending_statuses:
            return False
        try:
            save_account(email, password)
        except Exception as error:
            self.error.emit("Подключение iCloud", str(error))
            return False
        self.schedule = {}
        self.loaded_period = None
        today = datetime.now(MOSCOW).date()
        self.monday = today - timedelta(days=today.weekday())
        self.restore_schedule()
        self.render()
        self.load_schedule()
        return True

    @Slot(str, str, result=bool)
    def saveNote(self, key, text):
        lesson = self.visible_lessons.get(key)
        if lesson is None or not self.persist_lesson(lesson, text):
            return False
        self.render()
        return True

    @Slot(str, str)
    def setStatus(self, key, status):
        lesson = self.visible_lessons.get(key)
        if lesson is not None and status in STATUSES:
            self.select_status(lesson, status)

    @Slot(str)
    def togglePayment(self, key):
        lesson = self.visible_lessons.get(key)
        if lesson is not None and lesson.avito and not self.saving_statuses:
            self.mark(lesson)

    @Slot(str)
    def openCall(self, address):
        self.open_call(address)

    @Slot(str, bool)
    def setHomework(self, key, given):
        if key in self.visible_lessons:
            self.save_homework_mark(key, given)

    def save_homework_mark(self, key, given):
        try:
            save_homework(key, given)
            (self.given.add if given else self.given.discard)(key)
        except (DatabaseError, OSError) as error:
            self.error.emit("Домашнее задание", str(error))
        self.render()

    holstChanged = Signal()
    summaryReady = Signal(str, str)

    @Property("QVariantMap", notify=holstChanged)
    def holstJobs(self):
        return dict(self._holst_jobs)

    def holst_target(self, key):
        lesson = self.visible_lessons.get(key)
        if not lesson:
            return "", ""
        url = self.resources.get(title_key(lesson.title), ("", ""))[0]
        return holst.board_id(url), lesson.start.strftime("%d.%m.%Y %H:%M")

    @Slot(str, result=bool)
    def hasHolst(self, key):
        return bool(self.holst_target(key)[0])

    @Slot(str, bool)
    def requestSummary(self, key, refresh):
        board, stamp = self.holst_target(key)
        if not board or key in self._holst_jobs:
            return
        if not refresh:
            try:
                saved = holst.cached(board, key)
            except (DatabaseError, OSError) as exc:
                self.error.emit("Сводка", str(exc))
                return
            if saved:
                self.show_lesson_summary(key, board, saved)
                return
        self.run_holst(key, board, stamp, True)

    def show_lesson_summary(self, key, board, summary):
        self.updateProgress(key)
        if self.holst_target(key)[0] != board:
            self.set_notice("Сводка сохранена")
            return
        self.summaryReady.emit(key, summary)
        lesson = self.visible_lessons[key]
        student = STUDENT_NAMES.get(lesson.title, lesson.title)
        try:
            indices = self._progress.completed_indices(student)
        except (DatabaseError, OSError) as exc:
            self.error.emit("Маркеры Holst", str(exc))
            return
        if not indices:
            return
        self._holst_jobs[key] = "Отмечаю задания…"
        self.holstChanged.emit()
        future = self._holst_pool.submit(holst.mark_completed, board, indices)

        def finish():
            if not future.done():
                QTimer.singleShot(200, self, finish)
                return
            self._holst_jobs.pop(key, None)
            self.holstChanged.emit()
            try:
                future.result()
            except Exception as exc:
                self.error.emit("Маркеры Holst", str(exc) or "Не удалось отметить выполненные задания.")

        finish()

    pngChanged = Signal()
    previewReady = Signal(str)
    homeworkSent = Signal()

    def homework_url(self, key):
        lesson = self.visible_lessons.get(key)
        return self.resources.get(title_key(lesson.title), ("", ""))[1] if lesson else ""

    pasteFinished = Signal(bool)

    @Slot(bool)
    def pasteResult(self, ok):
        self.set_notice("Вставка запрошена. Проверьте вложения в Telegram." if ok else
                        "Автовставка отменена. Проверьте чат и буфер перед Ctrl+V.")

    @Slot(str, str, str, bool, result=bool)
    def openTelegram(self, key, url, text, homework):
        from . import telegram_desktop
        try:
            if not url or url != self.homework_url(key):
                raise ValueError("Проверьте ссылку Telegram и откройте карточку заново.")
            link, paste = telegram_desktop.target(url, "" if homework else text.strip())
            hint = ""
            if homework:
                state = self._png_state
                if (state.get("key") != key or state.get("url") != url or state.get("busy")
                        or state.get("board") != self.holst_target(key)[0]):
                    raise ValueError("Откройте предпросмотр ДЗ заново.")
                folder = telegram_desktop.copy_pages(self._png_pages)
                if folder is not None:
                    self._telegram_files.append(folder)
                hint = f"Скопировано страниц ДЗ: {len(self._png_pages)}."
                import win32clipboard
                sequence = win32clipboard.GetClipboardSequenceNumber()
                self.settings.setValue("telegram/title/" + key_for_chat(url), text.strip())
            elif paste:
                QGuiApplication.clipboard().setText(paste)
                hint = "Текст скопирован."
            if not QDesktopServices.openUrl(link):
                raise ValueError((hint + " Не удалось открыть Telegram Desktop. Проверьте установку приложения.").strip())
            if hint:
                self.set_notice(hint + " Проверьте чат и нажмите Ctrl+V в Telegram.")
            if homework and text.strip():
                import time
                self.set_notice("Ожидаю поле сообщения Telegram…")
                future = self._holst_pool.submit(telegram_desktop.paste_when_ready, text.strip(),
                                                 sequence, time.monotonic() + 6)
                future.add_done_callback(lambda f: self.pasteFinished.emit(
                    False if f.cancelled() or f.exception() else f.result()))
            return True
        except (ValueError, OSError) as exc:
            self.error.emit("Telegram", str(exc))
            return False

    @Slot()
    def loginTelegram(self):
        from .homework_telegram import LOGIN
        try:
            os.startfile(str(LOGIN))
        except OSError as exc:
            self.error.emit("Telegram", str(exc))

    @Slot(bool)
    def homeworkTelegram(self, send):
        from . import homework_telegram
        state = self._png_state
        if not state.get("images") or state.get("working") or state.get("sent"):
            return
        key = state["key"]
        if state["board"] != self.holst_target(key)[0] or state["url"] != self.homework_url(key):
            state.update(peer="", message="Ссылки изменились. Откройте предпросмотр заново.")
            self.pngChanged.emit()
            return
        if send and not state.get("peer"):
            return
        state.update(working=True, sending=send, login=False)
        self.pngChanged.emit()
        future = self._holst_pool.submit(homework_telegram.request, state["url"],
                                         state.get("peer") if send else None,
                                         state["images"] if send else None)

        def finish():
            if self._png_state is not state:
                return
            if not future.done():
                QTimer.singleShot(100, self, finish)
                return
            state.update(working=False, sending=False, peer="")
            try:
                state.update(future.result())
            except Exception as exc:
                state.update(message=str(exc))
            self.pngChanged.emit()
            if send and state.get("sent"):
                self.save_homework_mark(key, True)
                self.set_notice(f"ДЗ отправлено · {state['student']} · PNG: {state['sent']}")
                self.homeworkSent.emit()

        finish()

    @Property("QVariantMap", notify=pngChanged)
    def pngState(self):
        return dict(self._png_state)

    @Slot(str, int)
    def copyHomework(self, key, index):
        from . import homework_png
        board, _ = self.holst_target(key)
        if not board or self._png_state.get("busy") or self._png_state.get("sending"):
            return
        if index >= 0:
            if (self._png_state.get("key") != key or self._png_state.get("board") != board
                    or index >= len(self._png_pages)):
                return
            try:
                homework_png.copy(self._png_pages[index])
            except Exception as exc:
                self.error.emit("Копирование ДЗ", str(exc))
                return
            self._png_state.update(index=index, count=len(self._png_pages))
            self.pngChanged.emit()
            self.set_notice(f"ДЗ в буфере · PNG {index+1} из {len(self._png_pages)}")
            return
        self._png_pages = []
        title = self.visible_lessons[key].title
        self._png_state = dict(key=key, board=board, busy=True, url=self.homework_url(key),
                               student=STUDENT_NAMES.get(title, title))
        self._png_state["chatTitle"] = self.settings.value(
            "telegram/title/" + key_for_chat(self.homework_url(key)), self._png_state["student"], type=str)
        self.pngChanged.emit()
        future = self._holst_pool.submit(homework_png.collect, board)

        def finish():
            if not future.done():
                QTimer.singleShot(100, self, finish)
                return
            self._png_state["busy"] = False
            self.pngChanged.emit()
            try:
                if self.holst_target(key)[0] != board:
                    raise ValueError("Карточка изменилась. Скопируйте ДЗ заново.")
                self._png_pages = future.result()
                images = [bytes(homework_png.encode(p).toBase64()).decode("ascii") for p in self._png_pages]
                self._png_state.update(images=images, count=len(images), index=0)
                self.pngChanged.emit()
                self.previewReady.emit(key)
            except Exception as exc:
                self.error.emit("Копирование ДЗ", str(exc))

        finish()

    def run_holst(self, key, board, stamp, read):
        if not board or key in self._holst_jobs:
            return
        self._holst_jobs[key] = "Готовлю сводку…" if read else "Готовлю фреймы…"
        self.holstChanged.emit()
        frame_sizes = self.frame_size_overrides() if not read else None
        future = self._holst_pool.submit(holst.process, board, key, stamp, read, frame_sizes=frame_sizes)

        def finish():
            if not future.done():
                QTimer.singleShot(200, self, finish)
                return
            self._holst_jobs.pop(key, None)
            self.holstChanged.emit()
            try:
                result = future.result()
            except Exception as exc:
                self.error.emit(f"Holst · {stamp}", str(exc) or "Не удалось получить ответ Holst.")
                return
            if read:
                self.show_lesson_summary(key, board, result)
            else:
                self.set_notice(f"Holst · {stamp} · Фреймы готовы")

        finish()

    @Slot(str, str, str)
    def startLesson(self, key, call, board):
        if getattr(self, "_browser_job", None) is not None:
            return
        for address in (call, board):
            url = QUrl(address)
            if address and (not url.isValid() or url.scheme() not in ("https", "http") or not url.host()):
                self.error.emit("Запуск урока", "Недопустимая ссылка")
                return
        if not call and not board:
            return

        def finish_launch(browser_error=""):
            errors = [browser_error] if browser_error else []
            if board:
                try:
                    if QUrl(board).host() == "app.holst.so":
                        os.startfile("holst://open?url=" + quote(board, safe=""))
                        target, stamp = self.holst_target(key)
                        if target and target == holst.board_id(board):
                            self.run_holst(key, target, stamp, False)
                    elif not QDesktopServices.openUrl(QUrl(board)):
                        errors.append("Не удалось открыть ссылку на доску.")
                except OSError:
                    errors.append("Не удалось открыть доску. Проверьте, что установлен Holst Desktop.")
            if errors:
                self.error.emit("Запуск урока", "\n".join(errors))

        if not call:
            finish_launch()
            return

        script = Path(__file__).with_name("yandex_windows.ps1")
        try:
            code = script.read_text(encoding="utf-8-sig")
        except OSError as error:
            finish_launch(str(error))
            return
        job = QProcess(self)
        self._browser_job = job
        job.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)

        def finish(exit_code, exit_status=QProcess.ExitStatus.NormalExit):
            if self._browser_job is not job:
                return
            self._browser_job = None
            output = bytes(job.readAllStandardOutput()).decode("utf-8", "replace").strip()
            job.deleteLater()
            failed = exit_code != 0 or exit_status == QProcess.ExitStatus.CrashExit
            finish_launch((output or "Не удалось открыть Телемост в группе Window 2.") if failed else "")

        def timeout():
            if self._browser_job is job:
                job.kill()

        job.finished.connect(finish)
        job.errorOccurred.connect(lambda error: finish(1) if error == QProcess.ProcessError.FailedToStart else None)
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        job.start(str(shell), ["-NoProfile", "-NonInteractive", "-Command", code])
        # Only the fixed helper is executable. Lesson URLs travel as JSON on stdin.
        job.write((json.dumps({"call": call}) + "\n").encode())
        job.closeWriteChannel()
        QTimer.singleShot(20000, self, timeout)

    @Slot(str, str, str, str, str, result=bool)
    def bindRoom(self, key, label, address, board, telegram):
        lesson = self.visible_lessons.get(key)
        if lesson is None:
            return False
        try:
            save_binding(lesson.title, label, address, board, telegram)
        except (OSError, ValueError, DatabaseError) as error:
            self.error.emit("Комната", str(error))
            return False
        self.reload_call_directory()
        self.render()
        return True

    @Slot(str, result="QVariantMap")
    def reportDefaults(self, key):
        from .reports.settings import DEFAULT_TEACHER, DURATIONS, LESSONS_NAMES, SCHOOLS, STUDENT_SCHOOLS
        from .reports.yandex_form import HOMEWORK_OPTIONS, LATENESS_OPTIONS, LESSON_STATUS_OPTIONS

        lesson = self.visible_lessons[key]
        student = STUDENT_NAMES.get(lesson.title, lesson.title)
        minutes = (lesson.end - lesson.start).total_seconds() / 60
        board, _ = self.holst_target(key)
        topic = ""
        if board:
            try:
                topic = holst.summary_topic(holst.cached(board, key))
            except (DatabaseError, OSError):
                logging.warning("Не удалось прочитать тему занятия для отчёта", exc_info=True)
        return {
            "teacher": DEFAULT_TEACHER, "student": student, "schools": SCHOOLS, "lessonTopic": topic,
            "studentSchools": STUDENT_SCHOOLS, "subjects": LESSONS_NAMES,
            "durations": [str(value) for value in DURATIONS],
            "durationIndex": min(range(len(DURATIONS)), key=lambda index: abs(DURATIONS[index] - minutes)),
            "statuses": list(LESSON_STATUS_OPTIONS), "lateness": list(LATENESS_OPTIONS),
            "homework": list(HOMEWORK_OPTIONS),
        }

    @Slot(str, "QVariantMap", result=bool)
    def submitReport(self, key, fields):
        from .reports.yandex_form import fill_form

        lesson = self.visible_lessons.get(key)
        if lesson is None:
            return False
        teacher, student, topic = (fields[name].strip() for name in ("teacher", "student_name", "lesson_topic"))
        if not all((teacher, student, topic)):
            self.error.emit("Отчёт", "Укажите преподавателя, ученика и тему.")
            return False
        fields.update(teacher=teacher, student_name=student, lesson_topic=topic.ljust(10),
                      date=lesson.start.strftime("%d.%m.%Y"), time=lesson.start.strftime("%H:%M"))
        self.launch_report(fill_form, fields, lesson)
        return True

    @Slot(int)
    def navigate(self, days):
        if not self.canNavigate(days):
            return
        today = datetime.now(MOSCOW).date()
        self.monday = (self.monday + timedelta(days=days) if days
                       else today - timedelta(days=today.weekday()))
        self.render()

        if days and self.loaded_period and not self.loading_schedule and not self.cached:
            self.extend_schedule(days)
        else:
            self.deferred_edge = 0

    def extend_schedule(self, direction):
        first, last = self.loaded_period
        sunday = self.monday + timedelta(days=6)
        at_edge = (self.monday <= first if direction < 0 else sunday >= last)
        if not at_edge:
            self.deferred_edge = 0
            return
        if self.saving_statuses:
            self.deferred_edge = direction
            return
        if direction < 0:
            start, _ = week_bounds(adjacent_month(min(first, self.monday), -1), first)
            self.fetch_period(start, first - timedelta(days=1))
        else:
            _, end = week_bounds(last, adjacent_month(max(last, sunday), 1))
            self.fetch_period(last + timedelta(days=1), end)

    @Slot()
    def load_schedule(self):
        if self.saving_statuses:
            return
        today = datetime.now(MOSCOW).date()
        first, last = schedule_cache.bounds(today)
        if self.loaded_period and not self.cached:
            first = min(first, self.loaded_period[0])
            last = max(last, self.loaded_period[1])
        self.fetch_period(first, last)

    def fetch_period(self, first, last):
        if self.loading_schedule or self.saving_statuses:
            return
        self.loading_schedule = True
        self.changed.emit()
        self.set_notice("Показано сохранённое расписание. Обновляю из iCloud…" if self.cached else f"Загружаю расписание за {first:%d.%m.%Y} — {last:%d.%m.%Y}…")
        keys = set(self.rows) | set(self.lesson_notes) | set(self.reports)
        future = self.worker.submit(lambda: list(calendar_schedule(first, last, keys)))
        QTimer.singleShot(150, lambda: self.finish_schedule(future, first, last))

    def finish_schedule(self, future, first, last):
        if not future.done():
            QTimer.singleShot(150, lambda: self.finish_schedule(future, first, last))
            return
        self.loading_schedule = False
        self.changed.emit()
        if self.automatic_statuses:
            QTimer.singleShot(0, self.save_automatic_statuses)
        try:
            lessons = future.result()
        except Exception as error:
            self.set_notice(("Показано сохранённое расписание. " if self.cached else "") + f"Ошибка загрузки: {error}")
            return
        schedule = {day: entries for day, entries in self.schedule.items() if not first <= day <= last}
        for lesson in sorted(lessons, key=lambda item: item.start):
            schedule.setdefault(lesson.start.date(), []).append(lesson)
        self.schedule = schedule
        self.updateProgress()
        self.cache_schedule(first, last, schedule)
        if self.loaded_period:
            first = min(first, self.loaded_period[0])
            last = max(last, self.loaded_period[1])
        self.loaded_period = first, last
        self.cached = False
        try:
            rows = load_rows()
        except Exception as error:
            self.render()
            self.set_notice(f"Ошибка чтения Excel: {error}")
            return
        self.rows = rows.copy()
        self.render()
        for lesson in lessons:
            if lesson.avito:
                status = rows.get(lesson.key, (None, None, UNPAID))[2]
                rows[lesson.key] = (lesson.start.replace(tzinfo=None), lesson.title, status, lesson.amount)
        if rows != self.rows:
            self.commit(rows)
        self.syncIncome()

    def reload_call_directory(self):
        try:
            self.calls, self.bindings, self.resources, self.given = call_directory()
            self.calls_error = None
        except (OSError, UnicodeError, DatabaseError) as error:
            self.calls, self.bindings, self.resources, self.given = [], {}, {}, set()
            self.calls_error = str(error)

    def open_call(self, address):
        if not QDesktopServices.openUrl(QUrl(address)):
            self.error.emit("Звонок", "Не удалось открыть ссылку в браузере.")

    def persist_lesson(self, lesson, note):
        try:
            save_note_text(lesson.key, note)
        except (OSError, DatabaseError, ValueError) as error:
            self.error.emit("Сохранение занятия", str(error))
            return False
        _, historical_status, local_only = self.lesson_notes.get(lesson.key, ("", "", False))
        self.lesson_notes[lesson.key] = (note, historical_status, local_only)
        self.updateProgress(lesson.key)
        return True

    def select_status(self, lesson, status, save_automatically=False):
        if self.saving_statuses:
            return
        self.automatic_statuses.discard(lesson.key)
        if status == lesson.calendar_status and status == lesson.calendar_status_text:
            self.pending_statuses.pop(lesson.key, None)
        else:
            self.pending_statuses[lesson.key] = (lesson, status)
            if save_automatically:
                self.automatic_statuses.add(lesson.key)
                QTimer.singleShot(0, self.save_automatic_statuses)
        QTimer.singleShot(0, self.render)

    def save_automatic_statuses(self):
        self.save_calendar_changes(keys=self.automatic_statuses)

    def show_save_progress(self):
        completed, total = self.save_progress
        self.set_notice(f"Сохраняю изменения в iCloud: {completed} из {total}.")

    def save_calendar_changes(self, on_success=None, keys=None):
        if not self.pending_statuses or self.saving_statuses or self.loading_schedule:
            return
        changes = [change for key, change in self.pending_statuses.items() if keys is None or key in keys]
        if not changes:
            return
        self.automatic_statuses.difference_update(lesson.key for lesson, _ in changes)
        self.saving_statuses = True
        self.save_progress = (0, len(changes))
        self.changed.emit()
        self.show_save_progress()
        progress = SimpleQueue()

        future = self.worker.submit(update_lesson_statuses, changes, progress.put)

        def finish():
            try:
                while True:
                    self.save_progress = (progress.get_nowait(), len(changes))
            except Empty:
                self.show_save_progress()
            if not future.done():
                QTimer.singleShot(100, finish)
                return

            try:
                failures = future.result()
            except Exception as error:
                self.saving_statuses = False
                self.changed.emit()
                self.set_notice(f"Ошибка сохранения в iCloud: {error}")
                return
            updated_days = set()
            for lesson, status in changes:
                if lesson.key in failures:
                    continue
                day = lesson.start.date()
                self.schedule[day] = [
                    replace(item, calendar_status=status, calendar_status_text=status)
                    if item.key == lesson.key else item
                    for item in self.schedule.get(day, ())
                ]
                self.pending_statuses.pop(lesson.key, None)
                updated_days.add(day)
            self.saving_statuses = False
            for day in updated_days:
                self.cache_schedule(day, day, self.schedule)
            self.render()
            remaining = len(self.pending_statuses)
            summary = f"Сохранено в iCloud: {len(changes) - len(failures)}. Несохранённых: {remaining}."
            if failures:
                summary += f" {next(iter(failures.values()))}"
            self.set_notice(summary)
            edge, self.deferred_edge = self.deferred_edge, 0
            if not remaining and on_success is not None:
                QTimer.singleShot(0, on_success)
            elif edge and self.loaded_period:
                self.extend_schedule(edge)

        QTimer.singleShot(0, finish)

    def commit(self, rows, ledger=None):
        try:
            save_rows(rows, ledger)
        except PermissionError:
            self.error.emit("Excel", "Закройте книгу в Excel и повторите действие.")
            return
        except Exception as error:
            self.error.emit("Excel", str(error))
            return
        self.rows = rows
        self.render()
        return True

    def mark(self, lesson):
        try:
            rows = load_rows()
        except Exception as error:
            self.error.emit("Excel", str(error))
            return
        previous = rows.get(lesson.key, (None, None, UNPAID))[2]
        payment = UNPAID if previous == PAID else PAID
        rows[lesson.key] = (lesson.start.replace(tzinfo=None), lesson.title, payment, lesson.amount)
        if self.commit(rows) and payment == PAID:
            self.select_status(lesson, "Проведено", save_automatically=True)

    @Slot()
    def openEgeBank(self):
        import subprocess
        import sys

        script = Path(__file__).resolve().parents[1] / "ege_import.py"
        try:
            if not script.is_file():
                raise FileNotFoundError(f"Файл не найден: {script}")
            subprocess.Popen([sys.executable, str(script)], cwd=script.parent,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError as error:
            self.error.emit("Банк заданий ЕГЭ", str(error))

    @Slot()
    def open_excel(self):
        from os import startfile
        try:
            startfile(BOOK)
        except OSError as error:
            self.error.emit("Excel", str(error))

    def launch_report(self, fill_form, data, lesson):
        from .reports.yandex_form import HOMEWORK_OPTIONS, LATENESS_OPTIONS, LESSON_STATUS_OPTIONS

        answers = {
            "Преподаватель": data["teacher"], "Ученик": data["student_name"],
            "Школа": data["school"], "Предмет": data["lesson_name"],
            "Тема": data["lesson_topic"].strip(), "Дата": data["date"], "Время": data["time"],
            "Минут": data["duration"], "Занятие состоялось": LESSON_STATUS_OPTIONS[data["lesson_status_index"]],
            "Опоздание": LATENESS_OPTIONS[data["lateness_index"]], "Домашняя работа": HOMEWORK_OPTIONS[data["homework_index"]],
        }
        def filled():
            self.report_results.put((lesson, {
                "answers": answers,
                "lesson_start": lesson.start.isoformat(),
                "student": data["student_name"],
                "filled_at": datetime.now(MOSCOW).isoformat(timespec="seconds"),
            }, None))

        def failed(error):
            self.report_results.put((None, None, str(error)))

        def run():
            try:
                fill_form(**data, on_filled=filled, on_error=failed)
            except Exception as error:
                failed(error)

        threading.Thread(target=run, daemon=True).start()
        self.set_notice("Заполняю форму в браузере…")

    def check_report(self):
        while not self.saving_statuses:
            try:
                lesson, entry, error = self.report_results.get_nowait()
            except Empty:
                return
            if error is not None:
                self.error.emit("Мефодий", error)
                continue
            try:
                self.reports = save_report(lesson.key, entry)
            except (OSError, ValueError) as error:
                self.error.emit("Сохранение отчёта", str(error))
                continue
            if entry["answers"]["Занятие состоялось"] == "Да":
                lesson = next((item for item in self.schedule.get(lesson.start.date(), ())
                               if item.key == lesson.key), lesson)
                self.select_status(lesson, "Проведено", save_automatically=True)
            self.render()
            self.set_notice("Форма заполнена. Проверьте и отправьте её в браузере.")

    @Slot(str, result=bool)
    def unmarkReport(self, key):
        try:
            self.reports = unmark_report(key)
        except (OSError, ValueError) as error:
            self.error.emit("Отметка отчёта", str(error))
            return False
        self.render()
        self.set_notice("Отметка о заполнении отчёта снята.")
        return True

    @Slot(str, result=str)
    def reportText(self, key):
        entry = self.reports.get(key, {})
        answers = entry.get("answers")
        if answers:
            return "\n".join(f"{label}: {value}" for label, value in answers.items())
        return f"Ученик: {entry.get('student', '—')}\nЗаполнено: {entry.get('filled_at', '—')}\nОтветы этой формы ранее не сохранялись."

    @Property("QVariantList", notify=changed)
    def incomeList(self):
        return self.review

    @Property(str, notify=changed)
    def bankNotice(self):
        return self.bank_message

    @Property(bool, notify=changed)
    def bankBusy(self):
        return self.bank_busy or self.loading_schedule or self.saving_statuses

    @Property("QStringList", notify=changed)
    def payerLinks(self):
        return getattr(self, "payer_links", [])

    @Slot()
    def syncIncome(self):
        if self.bankBusy or self.cached or not self.loaded_period:
            return
        self.bank_busy = True
        self.bank_message = "Получаю поступления из Дзен-мани…"
        self.changed.emit()
        future = self.worker.submit(fetch_income, datetime.now(MOSCOW).date())

        def finish():
            if not future.done() or self.loading_schedule or self.saving_statuses:
                QTimer.singleShot(200, finish)
                return
            self.bank_busy = False
            try:
                self.transfers = future.result()
                self.reconcile()
            except Exception as error:
                self.bank_message = f"Ошибка сверки: {error}"
            self.changed.emit()

        QTimer.singleShot(200, finish)

    @Slot(str, result="QVariantMap")
    def splitOptions(self, ident):
        item = self.transfers.get(ident)
        if not item:
            return {}
        lessons = sorted((l for entries in self.schedule.values() for l in entries), key=lambda l: l.start)
        options = split_options(item, lessons, self.rows, load_ledger(), self.pending_statuses)
        return dict(total=int(item["amount"] * 100), options=options,
                    students=sorted({o["student"] for o in options}))

    @Slot(str, "QStringList", bool, int, result=bool)
    def splitIncome(self, ident, keys, remember, total):
        if self.bankBusy or len(keys) < 2:
            return False
        try:
            if self.transfers[ident]["amount"] * 100 != total:
                raise ValueError("Сумма перевода изменилась.")
            return self.reconcile(ident, keys, remember)
        except Exception as error:
            self.bank_message = str(error)
            return False
        finally:
            self.changed.emit()

    @Property("QVariantList", notify=changed)
    def processedList(self):
        return getattr(self, "processed", [])

    @Slot(str)
    def undoIncome(self, ident):
        if self.bankBusy:
            return
        try:
            self.reconcile(undo=ident)
        except Exception as error:
            self.bank_message = str(error)
        self.changed.emit()

    def reconcile(self, ident=None, key=None, remember=False, forget=None, undo=None):
        rows = load_rows()
        ledger = load_ledger()
        lessons = {l.key: l for entries in self.schedule.values() for l in entries}
        now = datetime.now(MOSCOW)
        pending = set(self.pending_statuses)
        matches = []
        if undo is not None:
            records = [r for r in ledger if r[:2] == ("transfer", undo)]
            if not records or undo not in self.transfers:
                raise ValueError("Обновите список поступлений.")
            ledger = [r for r in ledger if r[:2] != ("transfer", undo)]
            for record in records:
                lesson_key = record[2]
                if lesson_key in rows and not (len(record) > 3 and record[3] == PAID):
                    start, name, _, amount = rows[lesson_key]
                    rows[lesson_key] = (start, name, UNPAID, amount)
        elif forget is not None:
            ledger = [r for r in ledger if r[:3] != ("payer", *forget)]
        elif ident is not None:
            review = suggest(self.transfers, lessons.values(), rows, ledger, pending)
            options = next((r["keys"] for r in review if r["id"] == ident), [])
            if ident not in self.transfers or any(r[:2] == ("transfer", ident) for r in ledger):
                raise ValueError("Обновите список поступлений.")
            ledger = [r for r in ledger if r[:2] != ("manual", ident)]
            if key:
                if isinstance(key, list):
                    item = self.transfers[ident]
                    candidates = split_options(item, lessons.values(), rows, ledger, pending)
                    prices = {o["key"]: o["cents"] for o in candidates}
                    if (len(set(key)) != len(key) or not set(key) <= prices.keys()
                            or len({lessons[k].title for k in key}) != 1
                            or sum(prices[k] for k in key) != item["amount"] * 100):
                        raise ValueError("Проверьте даты и сумму занятий.")
                    matches = [(ident, lessons[k]) for k in key]
                elif key in options:
                    matches = [(ident, lessons[key])]
                else:
                    raise ValueError("Занятие изменилось. Обновите список.")
                payer = self.transfers[ident]["payer"]
                binding = ("payer", payer, matches[0][1].title)
                if remember and payer and not any(r[:3] == binding for r in ledger):
                    ledger.append(binding)
            else:
                ledger.append(("transfer", ident, "ignored"))
        newly_paid = [l for _, l in matches if rows.get(l.key, (None, None, None))[2] != PAID]
        for transaction, lesson in matches:
            rows[lesson.key] = (lesson.start.replace(tzinfo=None), lesson.title, PAID, lesson.amount)
            ledger.append(("transfer", transaction, lesson.key, UNPAID if lesson in newly_paid else PAID))
        if matches or ident is not None or forget is not None or undo is not None:
            if not self.commit(rows, ledger):
                self.bank_message = "Сверка не сохранена. Повторите после закрытия Excel."
                return False
            for lesson in newly_paid:
                if lesson.end <= now:
                    self.select_status(lesson, "Проведено", save_automatically=True)
        self.payer_links = sorted(r[1] + " → " + r[2] for r in ledger if r[0] == "payer")
        self.review = suggest(self.transfers, lessons.values(), rows, ledger, pending)
        history = {r[1]: rows.get(r[2]) for r in ledger if r[0] == "transfer"}
        self.processed = []
        for code, item in sorted(self.transfers.items(), key=lambda pair: pair[1]["day"], reverse=True):
            if code not in history:
                continue
            dates = []
            for record in ledger:
                if record[:2] == ("transfer", code) and record[2] in rows:
                    start, name, _, _ = rows[record[2]]
                    dates.append(f"{start:%d.%m %H:%M} · {name}")
            self.processed.append(dict(id=code, processed=True, student="\n".join(dates) or "Пропущено",
                                       label=f"{item['day']:%d.%m} · {item['amount']:g} ₽ · {item['name']}"))
        for row in self.review:
            previous = []
            for code, item in self.transfers.items():
                if row["payer"] and item["payer"] == row["payer"] and code != row["id"]:
                    student = history.get(code)
                    label = student[1] if student else "без привязки"
                    previous.append(f"{item['day']:%d.%m} · {item['amount']:g} ₽ · {label}")
            row["history"] = "   |   ".join(sorted(previous, reverse=True))
        self.bank_message = f"Сверка {now:%H:%M} · отмечено оплат: {len(matches)} · период 30 дней"
        if undo is not None:
            self.bank_message = "Перевод возвращён во вкладку «На проверку». Повторная привязка вручную."
        return True

    @Slot(str, str, bool)
    def linkIncome(self, ident, key, remember):
        if self.bankBusy:
            return
        try:
            self.reconcile(ident, key, remember)
        except Exception as error:
            self.bank_message = str(error)
        self.changed.emit()

    @Slot(str)
    def forgetPayer(self, label):
        if self.bankBusy:
            return
        try:
            self.reconcile(forget=label.split(" → ", 1))
        except Exception as error:
            self.bank_message = str(error)
        self.changed.emit()
