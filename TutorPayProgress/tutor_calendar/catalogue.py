"""Read the indexed Holst catalogue, keeping topic scores separate from task results."""
from collections import defaultdict
from functools import lru_cache
from html import unescape
from pathlib import Path
import json
import re

from .planning import GRADES

SOURCE = Path(__file__).resolve().parents[2] / "data" / "holst-ege.html"
SNAPSHOT = Path(__file__).with_name("assets") / "ege_catalog.json"
ROW = re.compile(r'<tr><td>(\d+\.\d+\.\d+)<td><a href="(https://app\.holst\.so/board/[\da-f-]+)">[^<]*</a><td>(.*?)<td><small>', re.S)


def normalize(number):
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
    return grouped
