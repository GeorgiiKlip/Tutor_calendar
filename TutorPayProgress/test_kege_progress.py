import unittest
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QCoreApplication, QObject

from tutor_calendar import catalogue, frame_copy, holst_clipboard, progress
from tutor_calendar.planning import extract


class KegeTests(unittest.TestCase):
    def test_attempts(self):
        app = QCoreApplication.instance() or QCoreApplication([])
        cal = QObject()
        cal.resources = cal.lesson_notes = cal.schedule = {}
        p = progress.Progress(cal, ":memory:")
        self.addCleanup(p.db.close)
        task = dict(n="KEGE-17859", number="5", title="Тест", subtype="Двоичная запись",
                    files=[], kege=True, board="test")
        with patch.object(catalogue, "published", return_value=[task]):
            p.open("A")
            self.assertTrue(p.act("add", dict(n="kege-17859", grade=1, title="", topic="",
                                             stamp="2026-12-14 10:00")))
            self.assertTrue(p.topicFrames("5")[0]["items"][0]["done"])
            p.open("B")
            self.assertFalse(p.topicFrames("5")[0]["items"][0]["done"])
            p.open("A")
            self.assertEqual(p.topicFrames("5")[0]["items"][0]["count"], 1)
        self.assertEqual(list(extract("KEGE-123-20 — легко\nДомашнее задание\nKEGE-555 — сложно")),
                         [("KEGE-123-20", 1)])

    def test_clipboard_changed_after_copy_stops_before_paste(self):
        src, dst = MagicMock(), MagicMock()
        dst.board = "student"
        frame = {"id": "source", "label": "№3"}
        info = {"link": "source-link", "label": "№3", "tree": "full-frame"}
        macro = holst_clipboard
        with (patch.object(macro, "_read", side_effect=[info, {"selected": ["source"]}, {"ids": []}]),
              patch.object(macro, "_foreground", return_value=42),
              patch.object(macro, "_active", return_value=True),
              patch.object(macro, "_is_holst", return_value=True),
              patch.object(macro, "_send") as key,
              patch.object(macro, "_open"),
              patch("win32clipboard.GetClipboardOwner", return_value=42),
              patch("win32clipboard.GetClipboardSequenceNumber", side_effect=[8, 9, 10])):
            with self.assertRaisesRegex(RuntimeError, "содержимое буфера изменились"):
                macro.copy_frame(src, dst, frame, "Фрейм 1 из 1", MagicMock())
            key.assert_called_once_with(42, ord("C"))

    def test_catalogue_cannot_receive_copies(self):
        with patch.object(catalogue, "boards", return_value={"5": ("source", "test")}):
            with self.assertRaises(ValueError):
                frame_copy.copy_kege("5", "source", {"KEGE-1"}, print, {}, print)
