import tempfile
from tutor_calendar import progress
import unittest
from concurrent.futures import Future
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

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
        cache.write("test", self.today, self.schedule, self.period)

    def test_scope_and_rollover(self):
        self.assertIsNone(cache.read("other", self.today))
        period, schedule = cache.read("test", self.today)
        self.assertEqual(period, self.period)
        self.assertEqual(len(schedule), 3)
        self.assertEqual(schedule[self.today], self.schedule[self.today])
        self.assertEqual(len(cache.read("test", self.today + timedelta(days=7))[1]), 2)

    def test_offline_then_empty_refresh(self):
        with patch.object(week, "Progress", lambda parent: progress.Progress(parent, ":memory:")):
            controller = week.CalendarController()
        self.addCleanup(controller.progress.db.close)
        self.enterContext(patch.object(controller, "syncIncome"))
        self.assertEqual(controller.state["lessons"][0]["key"], "0")
        controller.loading_schedule = True
        controller.navigate(-7)
        self.assertEqual(controller.state["lessons"][0]["key"], "-7")
        self.assertFalse(controller.canNavigate(-7))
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
