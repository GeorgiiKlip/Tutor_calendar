import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..paths import MARKS

HISTORY = MARKS / "mefodiy_reports.json"


def read_history():
    if not HISTORY.exists():
        return {}
    return json.loads(HISTORY.read_text(encoding="utf-8"))


def active_reports(history):
    return {key: entry for key, entry in history.items() if not entry.get("unmarked", False)}


def load_reports():
    return active_reports(read_history())


def save_report(key, entry):
    history = read_history()
    history[key] = entry
    return write_history(history)


def unmark_report(key):
    history = read_history()
    if key in history:
        history[key]["unmarked"] = True
        return write_history(history)
    return active_reports(history)


def write_history(reports):
    MARKS.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".json",
                            dir=MARKS, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(reports, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        except Exception:
            handle.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(HISTORY)
    finally:
        temporary.unlink(missing_ok=True)
    return active_reports(reports)
