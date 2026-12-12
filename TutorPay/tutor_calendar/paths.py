import ctypes
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
DATA = PROJECT / "data"


def desktop():
    buffer = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buffer) != 0:
        raise OSError("Не удалось определить путь к рабочему столу.")
    return Path(buffer.value)


MARKS = desktop() / "Tutor Calendar — отметки"
