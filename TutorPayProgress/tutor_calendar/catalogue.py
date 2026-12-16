"""Read the indexed Holst catalogue, keeping topic scores separate from task results."""
from collections import defaultdict
from functools import lru_cache
from html import unescape
from pathlib import Path
import json
import sqlite3
from contextlib import closing
from uuid import UUID
import re

from .planning import GRADES

SOURCE = Path(__file__).resolve().parents[2] / "data" / "holst-ege.html"
SNAPSHOT = Path(__file__).with_name("assets") / "ege_catalog.json"
ROW = re.compile(r'<tr><td>(\d+\.\d+\.\d+)<td><a href="(https://app\.holst\.so/board/[\da-f-]+)">[^<]*</a><td>(.*?)<td><small>', re.S)


BANK = SOURCE.parent / "ege"


def boards():
    try:
        blocks = json.loads((BANK / "progress-boards.json").read_bytes())
        return {str(n): (str(UUID(b["id"])), b["name"]) for b in blocks for n in b["nums"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def published():
    path = BANK / "ege_tasks.sqlite3"
    mapping = boards()
    if not mapping or not path.is_file():
        return []
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=1)) as db:
        data = db.execute("""
            SELECT id, exam_number, holst_board_id, subtype, origin, year, attachments, ordinal
            FROM tasks LEFT JOIN board_numbers ON task=id AND board=holst_board_id
            WHERE holst_board_id IS NOT NULL AND source='КЕГЭ'
            ORDER BY exam_number, ordinal, id
        """).fetchall()
    result = []
    for key, n, board, subtype, origin, year, files, ordinal in data:
        if mapping.get(str(n), ("",))[0] != board or not re.fullmatch(r"KEGE-\d+(?:-2[01])?", key):
            continue
        topic = subtype or "Без подтипа"
        title = " · ".join(filter(None, [f"№{ordinal}" if ordinal else "", topic, origin or str(year or "")]))
        result.append(dict(n=key, number=str(n), title=title, subtype=topic, kege=True,
                           board="https://app.holst.so/board/"+board, files=json.loads(files or "[]")))
    return result


def normalize(number):
    if number.upper().startswith("KEGE-"):
        return number.upper()
    if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{1,3}", number):
        return ".".join(f"{int(part):02d}" for part in number.split("."))
    return number


def read_html(path):
    text = path.read_text("utf-8-sig")
    rows = {normalize(n): [unescape(title), url] for n, url, title in ROW.findall(text)}
    if not rows or len(rows) != text.count("<tr><td>"):
        raise ValueError("Неполный каталог")
    return rows


@lru_cache(maxsize=1)
def catalogue(version):
    try:
        rows = read_html(SOURCE)
    except (OSError, ValueError):
        rows = json.loads(SNAPSHOT.read_text("utf-8"))
    return rows


def by_topic(history):
    try:
        version = SOURCE.stat().st_mtime_ns
    except OSError:
        version = None
    rows = catalogue(version)
    attempts = defaultdict(list)
    for entry in history:
        attempts[normalize(entry["n"])].append(entry)
    grouped = defaultdict(list)
    for n, (title, board) in rows.items():
        matches = attempts.get(n, [])
        last = matches[-1] if matches else None
        grouped[str(int(n.split(".")[0]))].append(dict(
            n=n, title=title, board=board, done=bool(matches), count=len(matches),
            stamp=last["stamp"] if last else "", grade=GRADES[last["grade"]] if last else ""))
    for item in published():
        matches = attempts.get(item["n"], [])
        last = matches[-1] if matches else None
        grouped[item["number"]].append(dict(item, done=bool(matches), count=len(matches),
            stamp=last["stamp"] if last else "", grade=GRADES[last["grade"]] if last else ""))
    return grouped

FRAME_INDEX = json.loads(SNAPSHOT.with_name("frames.json").read_text("utf8"))


def frames(number, tasks):
    remaining = {t["n"]: t for t in tasks if not t.get("kege")}
    topics = defaultdict(list)
    for task in tasks:
        if task.get("kege"):
            topics[task["subtype"]].append(task)
    groups = [dict(id="kege:"+label, label=label, kege=True, items=items)
              for label, items in topics.items()]
    for frame in FRAME_INDEX.get(number, []):
        items = [remaining.pop(n) for n in frame["indices"] if n in remaining]
        groups.append(dict(id=frame["id"], label=frame["label"], items=items))
    if remaining:
        groups.append(dict(id="", label="Без привязки к фрейму", items=list(remaining.values())))
    return groups
