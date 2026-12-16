"""Use the native Holst Desktop Ctrl+C / Ctrl+V workflow on Windows."""
import json
import os
from pathlib import Path
from contextlib import contextmanager
from threading import Lock
from time import monotonic, sleep
from urllib.parse import quote

from .telegram_desktop import control_key


_lock = Lock()

_TREE = """
const tree = n => [n.type, n.type==="frame" ? n.label : n.name ?? null,
                   (n.children ?? []).map(tree)];
"""

_SOURCE = _TREE + """
const f = holst.getNodeById(p);
if (f?.type!=="frame" || f.parent?.type!=="board")
    return {problem:"Исходный фрейм больше не найден."};
return {link:holst.getResultLink(f.id), label:f.label, tree:JSON.stringify(tree(f))};
"""

_SELECTED = """
return {selected:holst.getSelection().map(n=>n.id)};
"""

_FRAME_IDS = """
return {ids:holst.board.findAll(n=>n.type==="frame").map(n=>n.id)};
"""

_PASTED = _TREE + """
const before = new Set(p.before);
const copies = holst.board.findAll(n=>!before.has(n.id) &&
    n.type==="frame" && n.label===p.label && JSON.stringify(tree(n))===p.tree);
if (copies.length===1) {
    const copy = copies[0];
    if (copy.parent?.type!=="board") holst.board.appendChild(copy);
    const boxes = holst.board.children.filter(n=>n.id!==copy.id).map(n=>n.absoluteBounds);
    const x = boxes.reduce((right,b)=>Math.max(right,b.x+b.width+600),0);
    const y = boxes.reduce((top,b)=>Math.min(top,b.y),0);
    copy.update({x,y});
}
return {ids:copies.map(n=>n.id)};
"""


@contextmanager
def macro():
    if not _lock.acquire(blocking=False):
        raise RuntimeError("В Holst уже выполняется копирование фреймов.")
    try:
        yield
    finally:
        _lock.release()


def _read(client, code, data=None):
    return client.run("const p = " + json.dumps(data) + ";\n" + code, "Проверка копирования фрейма")


def _wait(check, seconds, error):
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        if result := check():
            return result
        sleep(0.25)
    raise RuntimeError(error)


def _is_holst(hwnd):
    import win32api
    import win32process

    if not hwnd:
        return False
    try:
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        process = win32api.OpenProcess(0x410, False, pid)
        try:
            exe = win32process.GetModuleFileNameEx(process, 0)
        finally:
            process.Close()
    except win32api.error:
        return False
    return Path(exe).name.casefold() == "holst.exe"


def _foreground():
    import win32gui

    hwnd = win32gui.GetForegroundWindow()
    return hwnd if _is_holst(hwnd) else None


def _active(client):
    try:
        parts = client.tool("resolve_board")
    except RuntimeError as exc:
        if "NO_ACTIVE_BOARD" in str(exc):
            return False
        raise
    for part in parts:
        if part.get("text", "").startswith("{"):
            data = json.loads(part["text"]).get("data", {})
            return data.get("source") == "active_tab" and data.get("boardId") == client.board
    return False


def _send(hwnd, key):
    import win32api
    import win32gui

    if (hwnd != win32gui.GetForegroundWindow()
            or any(win32api.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92, key))):
        raise RuntimeError("Оставьте Holst на переднем плане и отпустите клавиши.")
    if not control_key(key):
        raise RuntimeError("Windows не передала сочетание клавиш в Holst.")


def _open(url):
    os.startfile("holst://open?url=" + quote(url, safe=""))


def copy_frame(src, dst, frame, prefix, progress):
    import win32clipboard as clipboard

    info = _read(src, _SOURCE, frame["id"])
    if info["label"] != frame["label"]:
        raise RuntimeError("Исходный фрейм переименован. Повторите копирование.")
    _open(info["link"])
    progress(f"{prefix} · если нужно, выделите название «{frame['label']}» в Holst")

    def selected():
        hwnd = _foreground()
        if (hwnd and _active(src) and
                _read(src, _SELECTED)["selected"] == [frame["id"]]):
            return hwnd

    hwnd = _wait(selected, 20, "Выделите целый исходный фрейм в Holst и повторите копирование.")
    before_copy = clipboard.GetClipboardSequenceNumber()
    _send(hwnd, ord("C"))

    def copied():
        sequence = clipboard.GetClipboardSequenceNumber()
        if sequence != before_copy and _is_holst(clipboard.GetClipboardOwner()):
            return sequence

    sequence = _wait(copied, 8, "Holst не скопировал выделенный фрейм в буфер.")
    _open("https://app.holst.so/board/" + dst.board)
    progress(f"{prefix} · вставляю на доску ученика…")

    def destination():
        hwnd = _foreground()
        return hwnd if hwnd and _active(dst) else None

    hwnd = _wait(destination, 20, "Доска ученика не открылась в Holst Desktop.")
    before = _read(dst, _FRAME_IDS)["ids"]
    if not _active(dst) or sequence != clipboard.GetClipboardSequenceNumber():
        raise RuntimeError("Активная доска или содержимое буфера изменились.")
    _send(hwnd, ord("V"))

    def pasted():
        ids = _read(dst, _PASTED, dict(info, before=before))["ids"]
        if len(ids) == 1:
            return ids[0]
        if ids:
            raise RuntimeError("Holst вставил несколько одинаковых фреймов. Проверьте доску.")

    return _wait(pasted, 30, "Holst не подтвердил вставку целого фрейма. Проверьте доску ученика.")
