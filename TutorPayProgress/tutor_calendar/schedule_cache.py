"""Account-scoped calendar cache. A stored day can contain no lessons."""
from calendar import monthrange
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
    year, month = divmod(today.year * 12 + today.month - 3, 12)
    month += 1
    first = date(year, month, min(today.day, monthrange(year, month)[1]))
    return first, monday + timedelta(days=13)


def days_between(first, last):
    return (first + timedelta(days=offset) for offset in range((last - first).days + 1))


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


def read_days(email, first, last):
    if not email or not DATABASE.is_file():
        return {}
    account = account_id(email)
    schedule = {}
    with closing(sqlite3.connect(DATABASE, timeout=0.5)) as db:
        tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "snapshot" in tables:
            row = db.execute("SELECT monday, payload FROM snapshot WHERE account = ?", (account,)).fetchone()
            if row:
                monday = date.fromisoformat(row[0])
                start = max(first, monday - timedelta(days=7))
                end = min(last, monday + timedelta(days=13))
                schedule = {day: [] for day in days_between(start, end)}
                for item in json.loads(row[1]):
                    lesson = decode_lesson(item)
                    if lesson.start.date() in schedule:
                        schedule[lesson.start.date()].append(lesson)
        if "schedule_days" in tables:
            for day, payload in db.execute(
                "SELECT day, payload FROM schedule_days WHERE account = ? AND day BETWEEN ? AND ?",
                (account, first.isoformat(), last.isoformat()),
            ):
                schedule[date.fromisoformat(day)] = [decode_lesson(item) for item in json.loads(payload)]
    return schedule


def read(email, today):
    first, last = bounds(today)
    schedule = read_days(email, first, last)
    if today not in schedule:
        return None
    start = end = today
    while start > first and start - timedelta(days=1) in schedule:
        start -= timedelta(days=1)
    while end < last and end + timedelta(days=1) in schedule:
        end += timedelta(days=1)
    return (start, end), {day: schedule[day] for day in days_between(start, end) if schedule[day]}


def write(email, schedule, first, last):
    if not email:
        return
    account = account_id(email)
    rows = [
        (account, day.isoformat(), json.dumps([asdict(item) for item in schedule.get(day, ())],
                                              default=lambda value: value.isoformat(), ensure_ascii=False))
        for day in days_between(first, last)
    ]
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE, timeout=0.5)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS schedule_days (
            account TEXT NOT NULL, day TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (account, day)
        )""")
        db.executemany("INSERT OR REPLACE INTO schedule_days VALUES (?, ?, ?)", rows)
