import sqlite3
from contextlib import closing

from .paths import MARKS

DATABASE = MARKS / "lesson_notes.sqlite3"
STATUSES = ("Запланировано", "Проведено", "Отменено", "Платная отмена")


def ensure_schema(db):
    db.execute("BEGIN IMMEDIATE")
    db.execute("""CREATE TABLE IF NOT EXISTS lessons (
        event_key TEXT PRIMARY KEY, note TEXT NOT NULL, status TEXT NOT NULL,
        local_only INTEGER NOT NULL DEFAULT 0
    )""")
    if "local_only" not in {column[1] for column in db.execute("PRAGMA table_info(lessons)")}:
        db.execute("ALTER TABLE lessons ADD COLUMN local_only INTEGER NOT NULL DEFAULT 0")


def load_notes():
    if not DATABASE.is_file():
        return {}
    with closing(sqlite3.connect(DATABASE)) as db, db:
        ensure_schema(db)
        return {
            key: (note, status, bool(local_only))
            for key, note, status, local_only in db.execute("SELECT event_key, note, status, local_only FROM lessons")
        }


def save_note_text(key, note):
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE)) as db, db:
        ensure_schema(db)
        db.execute(
            """INSERT INTO lessons (event_key, note, status, local_only) VALUES (?, ?, '', 0)
               ON CONFLICT(event_key) DO UPDATE SET note = excluded.note""",
            (key, note),
        )
