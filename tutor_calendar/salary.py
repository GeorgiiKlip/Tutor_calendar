from collections import defaultdict
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from .paths import MARKS
from .reports.settings import STUDENT_NAMES


def archive_path(first):
    return MARKS / "Ведомости" / f"{first:%Y-%m}.json"


def load_statement(first):
    try:
        report = json.loads(archive_path(first).read_text(encoding="utf-8"))
        return add_hourly_rates(report)
    except FileNotFoundError:
        return None


def save_statement(first, report):
    path = archive_path(first)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        temporary.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def add_hourly_rates(report):
    total_amount = total_minutes = 0
    for student in report["students"]:
        amount = minutes = 0
        for lesson in student["lessons"]:
            if lesson["status"] == "Проведено" and lesson["amount"] is not None and lesson["minutes"] > 0:
                amount += lesson["amount"]
                minutes += lesson["minutes"]
        student["rate"] = amount * 60 / minutes if minutes else None
        total_amount += amount
        total_minutes += minutes
    report["rate"] = total_amount * 60 / total_minutes if total_minutes else None
    report["totals"]["rate"] = report["rate"]
    return report


def summarize(lessons, now=None):
    groups = defaultdict(list)
    earned = expected = minutes = missing = 0
    for lesson in sorted(lessons, key=lambda item: item.start):
        if not (
            lesson.source in ("Авито", "Мефодий", "UNEXT") or lesson.avito or lesson.mefodiy
        ):
            continue
        status = lesson.calendar_status or "Не отмечено"
        amount = 0 if status == "Отменено" else lesson.amount
        missing += amount is None
        value = amount or 0
        duration = max(0, (lesson.end - lesson.start).total_seconds() / 60)
        if status in ("Запланировано", "Не отмечено"):
            expected += value
        else:
            earned += value
        if status == "Проведено":
            minutes += duration
        name = STUDENT_NAMES.get(lesson.title, lesson.title)
        groups[name].append(dict(date=lesson.start.strftime("%d.%m.%Y"), time=lesson.start.strftime("%H:%M"),
                                 minutes=duration, status=status, amount=amount))
    students = []
    for name, rows in groups.items():
        total = sum(row["amount"] or 0 for row in rows)
        planned = sum(row["amount"] or 0 for row in rows if row["status"] in ("Запланировано", "Не отмечено"))
        held = [row for row in rows if row["status"] == "Проведено"]
        students.append(dict(name=name, lessons=rows, earned=total - planned, expected=planned, total=total,
                             lessonCount=len(rows), totalHours=sum(row["minutes"] for row in rows) / 60,
                             held=len(held), hours=sum(row["minutes"] for row in held) / 60,
                             cancelled=sum(row["status"] == "Отменено" for row in rows),
                             paidCancelled=sum(row["status"] == "Платная отмена" for row in rows)))
    students.sort(key=lambda row: (-row["total"], row["name"].casefold()))
    totals = {field: sum(student[field] for student in students)
              for field in ("lessonCount", "totalHours", "held", "hours", "earned", "total")}
    return add_hourly_rates(dict(totals=totals, earned=earned, expected=expected, hours=minutes / 60,
                                 students=students, missing=missing))
