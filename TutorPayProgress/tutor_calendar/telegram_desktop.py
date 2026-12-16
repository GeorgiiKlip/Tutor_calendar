"""Telegram Desktop handoff. Sending always requires confirmation in Telegram."""
import re
import time
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QMimeData, QTemporaryDir, QUrl
from PySide6.QtGui import QGuiApplication


def target(url, text=""):
    """Return a desktop link and any draft that must be pasted manually."""
    user = re.fullmatch(r"https://t\.me/([a-zA-Z][a-zA-Z0-9_]{0,31})/?", url)
    if user:
        link = "tg://resolve?domain=" + user[1]
        draft = "&text=" + quote(text, safe="")
        if text and len(link + draft) < 2000:
            return QUrl.fromEncoded((link + draft).encode()), ""
        return QUrl(link), text
    post = re.fullmatch(r"https://t\.me/c/(\d+)/(\d+)/?", url)
    if post:
        return QUrl(f"tg://privatepost?channel={post[1]}&post={post[2]}"), text
    if not url.startswith("https://t.me/"):
        raise ValueError("Проверьте ссылку на Telegram в карточке занятия.")
    return QUrl(url), text


def copy_pages(pages):
    from . import homework_png
    if not pages:
        raise ValueError("Нет страниц для копирования.")
    if len(pages) == 1:
        homework_png.copy(pages[0])
        return None
    # Keep files alive while Telegram previews the attachments.
    directory = QTemporaryDir()
    if not directory.isValid():
        raise OSError(directory.errorString())
    urls = []
    for i, page in enumerate(pages, 1):
        path = Path(directory.path()) / f"homework-{i:02}.png"
        path.write_bytes(bytes(homework_png.encode(page)))
        urls.append(QUrl.fromLocalFile(str(path)))
    mime = QMimeData()
    mime.setUrls(urls)
    QGuiApplication.clipboard().setMimeData(mime)
    return directory


def title_matches(title, expected):
    title = title.translate(dict.fromkeys(map(ord, "\u200e\u200f\u2066\u2067\u2068\u2069"))).strip()
    return bool(expected.strip()) and re.fullmatch(
        re.escape(expected.strip()) + r"(?:\s+[–—-]\s+\([\d ,]+\))?", title, re.I
    ) is not None


def control_key(key):
    import ctypes as c

    class KeyboardInput(c.Structure):
        _fields_ = [("key", c.c_ushort), ("scan", c.c_ushort),
                    ("flags", c.c_uint), ("timestamp", c.c_uint), ("extra", c.c_size_t)]

    # INPUT's union is sized for MOUSEINPUT, even for keyboard events.
    class Payload(c.Union):
        _fields_ = [("keyboard", KeyboardInput), ("padding", c.c_byte * (32 if c.sizeof(c.c_void_p) == 8 else 24))]

    class Input(c.Structure):
        _fields_ = [("kind", c.c_uint), ("payload", Payload)]

    events = (Input * 4)()
    for event, virtual_key, flags in zip(events, (17, key, key, 17), (0, 0, 2, 2)):
        event.kind = 1
        data = event.payload.keyboard
        data.key, data.flags = virtual_key, flags
    return c.windll.user32.SendInput(4, events, c.sizeof(Input)) == 4


def _paste():
    return control_key(ord("V"))


def paste_when_ready(expected, sequence, deadline):
    import win32api
    import win32clipboard
    import win32gui
    import win32process
    import comtypes
    import comtypes.client as client
    comtypes.CoInitialize()
    try:
        client.gen_dir = None
        uia = client.GetModule("UIAutomationCore.dll")
        automation = client.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
        candidate = None
        while time.monotonic() < deadline:
            time.sleep(.15)
            if sequence != win32clipboard.GetClipboardSequenceNumber():
                return False
            hwnd = win32gui.GetForegroundWindow()
            if not hwnd or not title_matches(win32gui.GetWindowText(hwnd), expected):
                if candidate:
                    return False
                continue
            pid = win32process.GetWindowThreadProcessId(hwnd)[1]
            process = win32api.OpenProcess(0x410, False, pid)
            try:
                if Path(win32process.GetModuleFileNameEx(process, 0)).name.lower() != "telegram.exe":
                    return False
            finally:
                process.Close()
            if not candidate:
                candidate = hwnd
                continue
            field = automation.GetFocusedElement()
            if not field or field.CurrentProcessId != pid or not field.CurrentHasKeyboardFocus:
                continue
            identity = field.CurrentAutomationId or ""
            if "ChatWidget" not in identity or "InputField" not in identity:
                continue
            if (time.monotonic() >= deadline or candidate != hwnd or hwnd != win32gui.GetForegroundWindow()
                    or not title_matches(win32gui.GetWindowText(hwnd), expected)
                    or sequence != win32clipboard.GetClipboardSequenceNumber()
                    or any(win32api.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92, 86))):
                return False
            return _paste()
        return False
    finally:
        comtypes.CoUninitialize()
