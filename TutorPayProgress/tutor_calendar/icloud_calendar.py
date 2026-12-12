import base64
import binascii
import re
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from html import unescape
from urllib.parse import urlsplit

import recurring_ical_events
from caldav import DAVClient
from caldav.lib.error import AuthorizationError, DAVError, ETagMismatchError
from win32cred import CredRead, CredWrite, CRED_TYPE_GENERIC, CRED_PERSIST_LOCAL_MACHINE
from pywintypes import error as WindowsError

from .reports.settings import STUDENT_NAMES, STUDENT_SCHOOLS

MOSCOW = timezone(timedelta(hours=3), "МСК")
MARKER = re.compile(r"\b(?:авито|avito)\b", re.IGNORECASE)
MEFODIY = re.compile(r"\bМефодий\b", re.IGNORECASE)
TUTORING = re.compile(r"\b(?:точно\s+сдам|репетиторство)\b", re.IGNORECASE)
CREDENTIAL = "Tutor Calendar/iCloud"
SERVER = "https://caldav.icloud.com/"


class CalendarWriteAccessError(Exception):
    pass


def load_account():
    try:
        credential = CredRead(CREDENTIAL, CRED_TYPE_GENERIC)
    except WindowsError as error:
        if error.winerror == 1168:
            return "", ""
        raise
    return credential["UserName"], credential["CredentialBlob"].decode("utf-16-le")


def save_account(email, password):
    email, password = email.strip(), password.strip()
    if not email or not password:
        raise ValueError("Укажите почту Apple Account и пароль приложения.")
    CredWrite({
        "Type": CRED_TYPE_GENERIC, "TargetName": CREDENTIAL,
        "UserName": email, "CredentialBlob": password,
        "Persist": CRED_PERSIST_LOCAL_MACHINE,
    })


def connect():
    email, password = load_account()
    if not email or not password:
        raise ValueError("Подключите Apple Account через «Настройки → Подключить iCloud».")
    return DAVClient(url=SERVER, username=email, password=password, timeout=20)


def home_calendar(client):
    matches = [calendar for calendar in client.principal().calendars() if calendar.name == "Домашний"]
    if len(matches) != 1:
        raise ValueError("В Apple Account должен быть один календарь «Домашний».")
    return matches[0]


def local_time(value):
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=MOSCOW)
    return value.astimezone(MOSCOW)


def recurrence_stamp(value):
    return local_time(value).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ") if isinstance(value, datetime) else ""


@dataclass(frozen=True)
class EventReference:
    uid: str
    href: str
    recurrence: object = None
    start: datetime | None = None


@dataclass(frozen=True)
class Lesson:
    key: str
    title: str
    start: datetime
    end: datetime
    avito: bool
    mefodiy: bool
    amount: int | float | None
    tutoring: bool
    calendar_status: str | None
    reference: EventReference
    source: str = ""
    calendar_status_text: str = ""


def imported_identity(key):
    calendar, _, identifier = key.partition("\n")
    if not calendar.endswith("@import.calendar.google.com"):
        return None
    match = re.fullmatch(r"_([0-9a-v]+)(?:_(\d{8}T\d{6}Z))?", identifier, re.IGNORECASE)
    if not match:
        return None
    encoded, occurrence = match.groups()
    try:
        uid = base64.b32hexdecode(encoded.upper() + "=" * (-len(encoded) % 8)).decode("utf-8")
    except (binascii.Error, UnicodeError, ValueError):
        return None
    return uid, occurrence or ""


def calendar_schedule(first_day, last_day, known_keys=()):
    aliases = {}
    for key in known_keys:
        identity = imported_identity(key)
        if identity:
            aliases.setdefault(identity, set()).add(key)
    first = datetime.combine(first_day, time.min, MOSCOW)
    last = datetime.combine(last_day + timedelta(days=1), time.min, MOSCOW)
    seen = set()
    with connect() as client:
        calendar = home_calendar(client)
        resources = calendar.search(start=first, end=last, event=True, expand=False)
        for resource in resources:
            data = resource.icalendar_instance
            components = data.walk("VEVENT")
            if any(any(prop in item for prop in ("RRULE", "RDATE", "RECURRENCE-ID")) for item in components):
                components = recurring_ical_events.of(data).between(first, last)
            for event in components:
                start = local_time(event.decoded("DTSTART", None))
                if start is None or not first <= start < last or str(event.get("STATUS", "")).upper() == "CANCELLED":
                    continue
                uid = str(event.get("UID") or "")
                if not uid:
                    continue
                end = local_time(event.decoded("DTEND", None))
                if end is None:
                    end = start + event.decoded("DURATION", timedelta(0))
                recurrence = event.decoded("RECURRENCE-ID", None)
                stamp = recurrence_stamp(recurrence)
                identity = uid, stamp
                if identity in seen:
                    continue
                seen.add(identity)
                title = str(event.get("SUMMARY") or "").strip() or "Без названия"
                description = str(event.get("DESCRIPTION") or "")
                plain = unescape(re.sub(r"<[^>]*>", " ", description)).strip()
                status = url_status(event.get("URL"))
                if not plain and status is None:
                    continue
                text = f"{title}\n{plain}"
                source = STUDENT_SCHOOLS.get(STUDENT_NAMES.get(title, title), "")
                if re.search(r"\bUNEXT\b", text, re.I):
                    source = "UNEXT"
                elif MARKER.search(text):
                    source = "Авито"
                elif MEFODIY.search(text) and not source:
                    source = "Мефодий"
                # Reuse the old Google subscription ID only when UID and instance match uniquely.
                candidates = aliases.get(identity, set())
                if not stamp and not candidates:
                    candidates = aliases.get((uid, recurrence_stamp(start)), set())
                key = next(iter(candidates)) if len(candidates) == 1 else f"icloud\n{uid}\n{stamp}"
                yield Lesson(
                    key, title, start, end, source == "Авито", source in ("Мефодий", "UNEXT"),
                    lesson_amount(description), bool(TUTORING.search(text)), status,
                    EventReference(uid, str(resource.url), recurrence, start),
                    source, status or "",
                )


def calendar_lessons(first, last, known_keys=()):
    for lesson in calendar_schedule(first, last, known_keys):
        if lesson.avito:
            yield lesson.key, lesson.title, lesson.start.replace(tzinfo=None), lesson.amount


def edit_calendar_data(data, reference, status):
    components = [item for item in data.walk("VEVENT") if str(item.get("UID", "")) == reference.uid]
    if not components:
        raise ValueError("Событие изменилось или было удалено. Обновите расписание.")
    master = next((item for item in components if "RECURRENCE-ID" not in item), None)
    target = master
    recurrence = reference.recurrence
    if recurrence is None and master is not None and ("RRULE" in master or "RDATE" in master):
        recurrence = master.decoded("DTSTART")
        if recurrence_stamp(recurrence) != recurrence_stamp(reference.start):
            raise ValueError("Не удалось определить повтор занятия. Обновите расписание.")
    if recurrence is not None:
        stamp = recurrence_stamp(recurrence)
        target = next((item for item in components if "RECURRENCE-ID" in item
                       and recurrence_stamp(item.decoded("RECURRENCE-ID")) == stamp), None)
    current = target if target is not None else master
    if current is None:
        raise ValueError("Повтор занятия больше недоступен. Обновите расписание.")
    previous = str(current.get("URL") or "")
    if previous and url_status(previous) is None:
        raise ValueError("Поле URL уже содержит другую ссылку. Освободите его в календаре.")
    updated = STATUS_URLS[status]
    description = str(current.get("DESCRIPTION") or "")
    # Older versions appended a separate status line. Preserve names and prices verbatim.
    cleaned = LEGACY_STATUS_LINE.sub("", description)
    if previous == updated and cleaned == description:
        return False
    if target is None:
        start = reference.start
        nearby = recurring_ical_events.of(data).between(start - timedelta(days=1), start + timedelta(days=1))
        occurrence = next((item for item in nearby if str(item.get("UID", "")) == reference.uid
                           and recurrence_stamp(item.decoded("RECURRENCE-ID", None)) == recurrence_stamp(recurrence)
                           and local_time(item.decoded("DTSTART", None)) == start), None)
        if occurrence is None:
            raise ValueError("Повтор занятия изменился. Обновите расписание.")
        target = deepcopy(occurrence)
        for property_name in ("RECURRENCE-ID", "RRULE", "RDATE", "EXDATE", "EXRULE"):
            target.pop(property_name, None)
        original_start = master.decoded("DTSTART")
        if isinstance(recurrence, datetime) and original_start.tzinfo is not None:
            recurrence = local_time(recurrence).astimezone(original_start.tzinfo)
        target.add("RECURRENCE-ID", recurrence)
        data.add_component(target)
    target.pop("URL", None)
    target.add("URL", updated)
    if cleaned != description:
        target.pop("DESCRIPTION", None)
        if cleaned:
            target.add("DESCRIPTION", cleaned)
    return True


def update_calendar_event(calendar, reference, status):
    host = urlsplit(reference.href).hostname or ""
    if urlsplit(reference.href).scheme != "https" or not (
        host == "caldav.icloud.com" or re.fullmatch(r"p\d+-caldav\.icloud\.com", host)
    ):
        raise ValueError("Некорректный адрес события iCloud.")
    try:
        resource = calendar.event_by_url(reference.href)
        with resource.edit_icalendar_instance() as data:
            changed = edit_calendar_data(data, reference, status)
            payload = data.to_ical() if changed else None
        if payload is not None:
            resource.save(raw_data=payload, increase_seqno=False, precondition="etag", no_create=True)
    except AuthorizationError as error:
        raise CalendarWriteAccessError("Apple Account не может изменять это событие.") from error
    except ETagMismatchError as error:
        raise RuntimeError("Событие изменилось в iCloud. Обновите расписание и повторите попытку.") from error
    except DAVError as error:
        raise RuntimeError(f"iCloud отклонил запрос ({type(error).__name__}).") from error



def update_lesson_status(reference, status):
    with connect() as client:
        update_calendar_event(home_calendar(client), reference, status)


def update_lesson_statuses(changes, report_progress):
    failures = {}
    try:
        with connect() as client:
            calendar = home_calendar(client)
            for index, (lesson, status) in enumerate(changes, 1):
                try:
                    update_calendar_event(calendar, lesson.reference, status)
                except Exception as error:
                    failures[lesson.key] = error
                finally:
                    report_progress(index)
    except Exception as error:
        # Connection/discovery failure leaves the whole batch available for retry.
        return dict.fromkeys((lesson.key for lesson, _ in changes), error)
    return failures


STATUS_URLS = {
    "Проведено": "https://completed",
    "Запланировано": "https://scheduled",
    "Отменено": "https://cancelled",
    "Платная отмена": "https://chargeable",
}
URL_STATUSES = {url: status for status, url in STATUS_URLS.items()}
LEGACY_STATUS_LINE = re.compile(
    r"(?:\r?\n|\A)[ \t]*(?:проведено|запланировано|планируется|отменено|отмена|"
    r"платная[ \t]*отмена|оплачено)[ \t]*\Z", re.IGNORECASE
)


def url_status(value):
    return URL_STATUSES.get(str(value or "").strip().lower().removesuffix("/"))


NUMBER = r"[0-9]+(?:[ \u00a0\u202f][0-9]{3})*(?:[.,][0-9]{1,2})?"
PRICE = re.compile(rf"(?<![\d.,])({NUMBER})\s*(?:₽|руб(?:лей|ля)?\b|RUB\b)", re.IGNORECASE)
BARE_AMOUNT = re.compile(rf"(?<![\w.,:/+−-])({NUMBER})(?![\w.,:/-])")


def lesson_amount(description):
    text = unescape(re.sub(r"<[^>]*>", " ", description or ""))
    match = PRICE.search(text) or BARE_AMOUNT.search(text)
    if not match:
        return None
    amount = re.sub(r"\s+", "", match[1]).replace(",", ".")
    return float(amount) if "." in amount else int(amount)


