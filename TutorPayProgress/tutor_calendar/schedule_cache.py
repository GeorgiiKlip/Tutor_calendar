"""Local three-week snapshot. Only replace after a complete fetch."""
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import date, datetime, timedelta
from hashlib import sha256

from .icloud_calendar import EventReference, Lesson, MOSCOW
from .paths import DATA

DATABASE = DATA / "schedule.sqlite3"


def bounds(today):
    monday = today - timedelta(days=today.weekday())
    return monday - timedelta(days=7), monday + timedelta(days=13)


def decode_lesson(row):
    ref = row.pop("reference")
    for field in ("start", "end"):
        row[field] = datetime.fromisoformat(row[field]).astimezone(MOSCOW)
    if ref["start"]:
        ref["start"] = datetime.fromisoformat(ref["start"]).astimezone(MOSCOW)
    value = ref["recurrence"]
    if value:
        ref["recurrence"] = (date if len(value) == 10 else datetime).fromisoformat(value)
    return Lesson(reference=EventReference(**ref), **row)


def account_id(email):
    return sha256(email.strip().casefold().encode()).hexdigest()


def read(email, today):
    if not email or not DATABASE.is_file():
        return None
    with closing(sqlite3.connect(DATABASE, timeout=0.1)) as db:
        row = db.execute("SELECT monday, payload FROM snapshot WHERE account = ?",
                         (account_id(email),)).fetchone()
    if not row:
        return None
    first, last = bounds(date.fromisoformat(row[0]))
    start, end = bounds(today)
    if not first <= today <= last:
        return None
    period = max(start, first), min(end, last)
    schedule = {}
    for item in json.loads(row[1]):
        lesson = decode_lesson(item)
        day = lesson.start.date()
        if period[0] <= day <= period[1]:
            schedule.setdefault(day, []).append(lesson)
    return period, schedule


def write(email, today, schedule, period):
    first, last = bounds(today)
    if not email or not period or period[0] > first or period[1] < last:
        return
    rows = [asdict(item) for day, entries in schedule.items()
            if first <= day <= last for item in entries]
    payload = json.dumps(rows, default=lambda value: value.isoformat(), ensure_ascii=False)
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE, timeout=0.1)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS snapshot (account TEXT PRIMARY KEY, monday TEXT, payload TEXT)")
        db.execute("INSERT OR REPLACE INTO snapshot VALUES (?, ?, ?)",
                   (account_id(email), (first + timedelta(days=7)).isoformat(), payload))
