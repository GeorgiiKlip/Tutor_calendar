import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tutor_calendar import telegram_desktop as tg


class DesktopTests(unittest.TestCase):
    def test_links(self):
        message = "Задание №1\nhttps://example.org/?a=b&c=+#"
        link, paste = tg.target("https://t.me/Example", message)
        self.assertEqual(paste, "")
        self.assertEqual(parse_qs(urlsplit(bytes(link.toEncoded()).decode()).query)["text"], [message])
        link, paste = tg.target("https://t.me/c/12345/3", message)
        self.assertEqual(link.toString(), "tg://privatepost?channel=12345&post=3")
        self.assertEqual(paste, message)
        self.assertEqual(tg.target("https://t.me/Example", "Я"*500)[1], "Я"*500)

    def test_guard(self):
        import comtypes.client
        import win32gui, win32api, win32process, win32clipboard
        field = SimpleNamespace(CurrentProcessId=7, CurrentHasKeyboardFocus=True,
                                CurrentAutomationId="HistoryView::ChatWidget.class Ui::InputField")
        with (patch.object(comtypes.client, "CreateObject") as create,
              patch.object(win32gui, "GetForegroundWindow", return_value=42) as window,
              patch.object(win32gui, "GetWindowText", return_value="\u200eИван – (123)") as title,
              patch.object(win32process, "GetWindowThreadProcessId", return_value=(1, 7)),
              patch.object(win32api, "OpenProcess"),
              patch.object(win32api, "GetAsyncKeyState", return_value=0),
              patch.object(win32process, "GetModuleFileNameEx", return_value="Telegram.exe"),
              patch.object(win32clipboard, "GetClipboardSequenceNumber", return_value=10) as seq,
              patch.object(tg, "_paste", return_value=True) as paste):
            create.return_value.GetFocusedElement.return_value = field
            def attempt():
                return tg.paste_when_ready("Иван", 10, time.monotonic()+2)
            self.assertTrue(attempt())
            seq.return_value = 11
            self.assertFalse(attempt())
            seq.return_value = 10
            window.side_effect = [42, 42, 99]
            self.assertFalse(attempt())
            window.side_effect = None
            title.side_effect = ["Иван", "Иван Петров"]
            self.assertFalse(attempt())
            paste.assert_called_once()
