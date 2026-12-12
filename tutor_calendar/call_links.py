import re
import sqlite3
from contextlib import closing
from urllib.parse import urlsplit

from .paths import MARKS, PROJECT

DATABASE = MARKS / "call_links.sqlite3"


def title_key(title):
    return " ".join(title.casefold().split())


def telegram_url(value):
    value = value.strip()
    if not value:
        return ""
    if re.fullmatch(r"@?[a-zA-Z][a-zA-Z0-9_]{0,31}", value):
        return "https://t.me/" + value.lstrip("@")
    if value.startswith(("t.me/", "telegram.me/")):
        value = "https://" + value
    parsed = urlsplit(value)
    if (parsed.scheme not in ("https", "http") or parsed.netloc.lower() not in ("t.me", "telegram.me")
            or not parsed.path.strip("/") or any(c.isspace() for c in value)):
        raise ValueError("Введите @username или ссылку t.me на чат или группу.")
    return parsed._replace(scheme="https", netloc="t.me").geturl()


def save_binding(title, label, address, board="", telegram=""):
    label, address, board = label.strip(), address.strip(), board.strip()
    telegram = telegram_url(telegram)
    for url in (address, board):
        parsed = urlsplit(url)
        if url and (parsed.scheme not in ("http", "https") or not parsed.hostname
                    or any(c.isspace() for c in url)):
            raise ValueError("Введите полную ссылку http или https.")
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE)) as db, db:
        ensure_tables(db)
        if address:
            db.execute("INSERT OR REPLACE INTO rooms VALUES (?, ?)", (address, label or title))
        db.execute("INSERT OR REPLACE INTO bindings VALUES (?, ?)", (title_key(title), address))
        db.execute("INSERT OR REPLACE INTO resources VALUES (?, ?, ?)", (title_key(title), board, telegram))


def ensure_tables(db):
    db.execute("CREATE TABLE IF NOT EXISTS rooms (address TEXT PRIMARY KEY, label TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS bindings (title TEXT PRIMARY KEY, address TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS resources (title TEXT PRIMARY KEY, board TEXT, telegram TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS homework_given (event_key TEXT PRIMARY KEY)")


def save_homework(key, given):
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE)) as db, db:
        ensure_tables(db)
        if given:
            db.execute("INSERT OR IGNORE INTO homework_given VALUES (?)", (key,))
        else:
            db.execute("DELETE FROM homework_given WHERE event_key = ?", (key,))


def call_directory():
    calls = load_calls()
    if not DATABASE.exists():
        return calls, {}, {}, set()
    with closing(sqlite3.connect(DATABASE)) as db:
        ensure_tables(db)
        resources = {k: (b, t) for k, b, t in db.execute("SELECT title, board, telegram FROM resources")}
        given = {row[0] for row in db.execute("SELECT event_key FROM homework_given")}
        rooms = dict((address, label) for label, address in calls)
        rooms.update(db.execute("SELECT address, label FROM rooms ORDER BY label"))
        bindings = dict(db.execute("SELECT title, address FROM bindings"))
    return [(label, address) for address, label in rooms.items()], bindings, resources, given


def load_calls():
    path = PROJECT / "config" / "links.txt"
    if not path.is_file():
        return []
    calls = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        label, _, address = line.partition(";")
        label, address = label.strip(), address.strip()
        try:
            url = urlsplit(address)
            host = url.hostname or ""
        except ValueError:
            continue
        if label and url.scheme in ("https", "http") and (
            host in ("telemost.yandex.ru", "telemost.yandex.com", "ktalk.ru")
            or host.endswith(".ktalk.ru")
        ):
            calls.append((label, address))
    return calls


def words(text):
    return sorted(re.findall(r"[^\W_]+", text.casefold().replace("ё", "е")))


def match_call(title, calls):
    tokens = words(title)
    exact = {url for name, url in calls if words(name) == tokens}
    if len(exact) == 1:
        return exact.pop()
    # Calendar titles can also include the tutoring platform.
    core = [word for word in tokens if word not in ("авито", "avito")]
    matches = {url for name, url in calls if words(name) == core}
    return matches.pop() if len(matches) == 1 else None
