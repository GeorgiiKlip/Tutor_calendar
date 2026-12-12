import os
import time
from datetime import date, timedelta
from decimal import Decimal
from collections import defaultdict

import requests

from .paths import PROJECT
from .payments import PAID


def fetch_income(today):
    token = os.getenv("ZENMONEY_TOKEN", "").strip()
    if not token:
        path = PROJECT.parent.parent / "Dashbord_finances" / "token_dzen.txt"
        if not path.is_file():
            raise ValueError("Укажите ZENMONEY_TOKEN для подключения Дзен-мани.")
        token = path.read_text(encoding="utf-8-sig").strip()
    if not token or not token.isascii() or not token.isprintable() or " " in token:
        raise ValueError("Проверьте токен Дзен-мани.")
    response = requests.post("https://api.zenmoney.ru/v8/diff/",
                             headers={"Authorization": "Bearer " + token},
                             json={"currentClientTimestamp": int(time.time()), "serverTimestamp": 0},
                             timeout=(8, 45), allow_redirects=False)
    if response.status_code != 200:
        raise ValueError(f"Дзен-мани вернул код {response.status_code}.")
    data = response.json(parse_float=Decimal)
    rub = {i["id"] for i in data["instrument"] if i["shortTitle"] in ("RUB", "RUR")}
    result = {}
    for row in data["transaction"]:
        if (row.get("deleted") or row.get("hold") or row.get("outcome")
                or not row.get("income") or row["income"] <= 0 or row["incomeInstrument"] not in rub):
            continue
        day = date.fromisoformat(row["date"])
        if not today - timedelta(days=30) <= day <= today:
            continue
        name = " ".join((row.get("originalPayee") or row.get("payee") or "").split())
        payer = name.casefold().replace("ё", "е")
        if payer in {"сбп", "перевод", "перевод сбп", "перевод по сбп", "пополнение", "зачисление", "входящий перевод", "перевод с карты"}:
            payer = ""
        result[row["id"]] = dict(day=day, amount=Decimal(row["income"]), payer=payer,
                                 name=name or row.get("comment") or "Без имени")
    return result


def available_lessons(lessons, ledger, pending):
    linked = {r[2] for r in ledger if r[0] == "transfer"}
    return [l for l in lessons if l.avito and l.amount and l.key not in pending and l.key not in linked
            and l.calendar_status not in ("Отменено", "Платная отмена")]


def split_options(item, lessons, rows, ledger, pending):
    options = []
    for lesson in available_lessons(lessons, ledger, pending):
        amount = Decimal(str(lesson.amount))
        if 0 < amount < item["amount"] and rows.get(lesson.key, (None, None, None))[2] != PAID:
            options.append(dict(key=lesson.key, student=lesson.title, cents=int(amount * 100),
                                label=f"{lesson.start:%d.%m.%Y  %H:%M}     {amount:g} ₽"))
    return options


def payer_students(ledger):
    bindings = defaultdict(set)
    for kind, payer, student, *_ in ledger:
        if kind == "payer" and payer:
            bindings[payer].add(student)
    return bindings


def possible_students(students, amount, prices, unpaid_prices):
    candidates = set()
    for student in students:
        if amount in prices[student]:
            candidates.add(student)
            continue
        # A payment for several lessons can equal another student's single rate.
        totals = {Decimal(0)}
        for price in unpaid_prices[student]:
            if price >= amount:
                continue
            totals.update({total + price for total in totals if total + price <= amount})
            if amount in totals:
                candidates.add(student)
                break
    return candidates


def suggest(income, lessons, rows, ledger, pending):
    bindings = payer_students(ledger)
    lessons = list(lessons)
    used = {r[1] for r in ledger if r[0] == "transfer"}
    available = available_lessons(lessons, ledger, pending)
    prices = defaultdict(set)
    unpaid_prices = defaultdict(list)
    for lesson in lessons:
        if lesson.avito and lesson.amount:
            prices[lesson.title].add(Decimal(str(lesson.amount)))
    for lesson in available:
        if rows.get(lesson.key, (None, None, None))[2] != PAID:
            unpaid_prices[lesson.title].append(Decimal(str(lesson.amount)))
    paid = {key for key, row in rows.items() if row[2] == PAID}
    review = []
    for ident, item in sorted(income.items(), key=lambda pair: pair[1]["day"], reverse=True):
        if ident in used:
            continue
        students = bindings[item["payer"]]
        candidates = possible_students(students, item["amount"], prices, unpaid_prices)
        day = item["day"]
        options = [l for l in available if Decimal(str(l.amount)) == item["amount"]]
        options.sort(key=lambda l: (l.title not in students, l.key in paid,
                                    abs((l.start.date() - day).days), l.start.date() > day, l.start))
        recommend = options and options[0].key not in paid and (not students or options[0].title in students)
        review.append(dict(id=ident, label=f"{day:%d.%m}   ·   {item['amount']:g} ₽   ·   {item['name']}",
                           payer=item["payer"], student=", ".join(sorted(candidates or students)),
                           suggestedIndex=0 if recommend else -1,
                           ambiguous=len(candidates) > 1, keys=[l.key for l in options],
                           choices=[f"{l.start:%d.%m %H:%M}   {l.title}" +
                                    (" · оплачено" if l.key in paid else "") for l in options]))
    return review
