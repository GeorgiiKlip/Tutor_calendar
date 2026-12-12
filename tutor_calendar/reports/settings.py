import json
from pathlib import Path


SCHOOLS = ["Мефодий", "UNEXT"]
LESSONS_NAMES = ["Информатика", "Математика"]
DURATIONS = [45, 60, 90]

# Автовыбор школы («Чей ученик») по имени ученика.
_file = Path(__file__).resolve().parents[2] / "config/student_mapping.json"
_mapping = json.loads(_file.read_text(encoding="utf8")) if _file.exists() else {}
STUDENT_SCHOOLS = _mapping.get("STUDENT_SCHOOLS", {})
STUDENT_NAMES = _mapping.get("STUDENT_NAMES", {})

DEFAULT_TEACHER = _mapping.get("DEFAULT_TEACHER", "")
FORM_URL = _mapping.get("FORM_URL", "")
