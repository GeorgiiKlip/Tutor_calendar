import json
import sqlite3
import tempfile
from tutor_calendar import progress
import unittest
from concurrent.futures import Future
from contextlib import closing
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication
from PySide6.QtTest import QTest

from tutor_calendar import schedule_cache as cache, week_window as week
from tutor_calendar.icloud_calendar import EventReference, Lesson, MOSCOW


class ScheduleCacheTest(unittest.TestCase):
    def setUp(self):
        self.app = QCoreApplication.instance() or QCoreApplication([])
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch.object(cache, "DATABASE", Path(directory.name) / "cache.db"))
        self.enterContext(patch.multiple(week, load_account=lambda: ("test", ""),
                                         load_rows=dict, load_notes=dict, load_reports=dict,
                                         call_directory=lambda: ([], {}, {}, set())))
        self.today = datetime.now(MOSCOW).date()
        self.period = cache.bounds(self.today)
        self.schedule = {}
        for offset in (-7, 0, 7, 14):
            day = self.today + timedelta(days=offset)
            start = datetime.combine(day, datetime.min.time(), MOSCOW)
            ref = EventReference("id", "https://example.org", start, start)
            self.schedule[day] = [Lesson(str(offset), "Test", start, start + timedelta(hours=1),
                                         False, False, None, True, None, ref)]
        cache.write("test", self.schedule, *self.period)

    def test_scope_and_rollover(self):
        self.assertIsNone(cache.read("other", self.today))
        period, schedule = cache.read("test", self.today)
        self.assertEqual(period, self.period)
        self.assertEqual(len(schedule), 3)
        self.assertEqual(schedule[self.today], self.schedule[self.today])
        self.assertEqual(len(cache.read("test", self.today + timedelta(days=7))[1]), 3)
        self.assertEqual(cache.bounds(date(2028, 4, 30))[0], date(2028, 2, 29))

    def test_existing_snapshot_and_empty_day_override(self):
        lesson = self.schedule[self.today][0]
        payload = json.dumps([asdict(lesson)], default=lambda value: value.isoformat())
        monday = self.today - timedelta(days=self.today.weekday())
        with closing(sqlite3.connect(cache.DATABASE)) as db, db:
            db.execute("CREATE TABLE snapshot (account TEXT PRIMARY KEY, monday TEXT, payload TEXT)")
            db.execute("INSERT INTO snapshot VALUES (?, ?, ?)", (cache.account_id("legacy"), monday.isoformat(), payload))
        days = cache.read_days("legacy", self.today, self.today + timedelta(days=1))
        self.assertEqual(days, {self.today: [lesson], self.today + timedelta(days=1): []})
        cache.write("legacy", {}, self.today, self.today)
        self.assertEqual(cache.read_days("legacy", self.today, self.today), {self.today: []})

    def test_offline_then_empty_refresh(self):
        with patch.object(week, "Progress", lambda parent: progress.Progress(parent, ":memory:")):
            controller = week.CalendarController()
        self.addCleanup(controller.progress.db.close)
        self.enterContext(patch.object(controller, "syncIncome"))
        self.assertEqual(controller.state["lessons"][0]["key"], "0")
        controller.loading_schedule = True
        controller.navigate(-7)
        self.assertEqual(controller.state["lessons"][0]["key"], "-7")
        self.assertTrue(controller.canNavigate(-7))
        self.assertFalse(controller.canNavigate(-70))
        with patch.object(controller, "fetch_period") as fetch:
            controller.load_schedule()
            fetch.assert_called_once_with(*self.period)
        failed = Future()
        failed.set_exception(OSError("offline"))
        controller.finish_schedule(failed, *self.period)
        self.assertEqual(len(cache.read("test", self.today)[1]), 3)
        self.assertTrue(controller.cached)
        fresh = Future()
        fresh.set_result([])
        controller.finish_schedule(fresh, *self.period)
        self.assertEqual(controller.state["lessons"], [])
        self.assertEqual(cache.read("test", self.today)[1], {})
        self.assertFalse(controller.cached)

    def test_school_hours_use_saved_period_without_icloud(self):
        with patch.object(week, "Progress", lambda parent: progress.Progress(parent, ":memory:")):
            controller = week.CalendarController()
        self.addCleanup(controller.progress.db.close)
        first, last = date(2020, 2, 10), date(2020, 2, 29)
        start = datetime.combine(first, datetime.min.time(), MOSCOW)
        lesson = replace(self.schedule[self.today][0], start=start, end=start + timedelta(hours=1),
                         source="UNEXT", calendar_status="Проведено")
        cache.write("test", {first: [lesson]}, first, last)
        controller.pending_statuses[lesson.key] = lesson, "Отменено"

        results = []
        controller.schoolReady.connect(lambda *args: results.append(args))
        with patch.object(week, "calendar_schedule") as cloud:
            controller.requestSchoolHours(2020, 2, False, True)
            rows, error, note = results.pop()
            self.assertEqual(error, "")
            self.assertIn("01.02", note)
            self.assertNotIn("10.02", note)
            self.assertEqual([row["status"] for row in rows], ["Отменено"])
            self.assertFalse(rows[0]["included"])

            controller.requestSchoolHours(2020, 2, True, True)
            self.assertEqual(results.pop()[:2], ([], ""))

            controller.requestSchoolHours(2020, 1, False, True)
            self.assertIn("нет локального расписания", results.pop()[1])
            cloud.assert_not_called()

            def load_missing(start, end, keys):
                if start == date(2020, 2, 1):
                    return []
                raise OSError("offline")

            # A saved empty day splits the missing part into two requests.
            cache.write("test", {}, date(2020, 2, 5), date(2020, 2, 5))
            cloud.side_effect = load_missing
            controller.requestSchoolHours(2020, 2, False, False)
            for _ in range(10):
                if results:
                    break
                QTest.qWait(50)
            rows, error, note = results.pop()
            self.assertEqual(error, "")
            self.assertIn("06.02", note)
            self.assertNotIn("01.02", note)
            self.assertEqual([call.args[:2] for call in cloud.call_args_list], [
                (date(2020, 2, 1), date(2020, 2, 4)),
                (date(2020, 2, 6), date(2020, 2, 9)),
            ])
            self.assertEqual(cache.read_days("test", date(2020, 2, 1), date(2020, 2, 1)),
                             {date(2020, 2, 1): []})

            cloud.reset_mock(side_effect=True, return_value=True)
            cloud.return_value = []
            controller.requestSchoolHours(2020, 2, False, False)
            for _ in range(10):
                if results:
                    break
                QTest.qWait(50)
            self.assertEqual(results.pop()[1], "")
            cloud.assert_called_once()
            self.assertEqual(len(cache.read_days("test", date(2020, 2, 1), date(2020, 2, 15))), 15)

            cloud.reset_mock()
            controller.requestSchoolHours(2020, 2, False, False)
            self.assertEqual(results.pop()[1], "")
            cloud.assert_not_called()
