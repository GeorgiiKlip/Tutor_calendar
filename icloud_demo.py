from datetime import datetime, timedelta, timezone
from getpass import getpass

from caldav import DAVClient

email = input("Почта Apple Account: ").strip()
password = getpass("Пароль приложения: ")

with DAVClient(
    url="https://caldav.icloud.com/",
    username=email,
    password=password,
) as client:
    calendars = client.principal().calendars()
    matches = [calendar for calendar in calendars if calendar.name == "Домашний"]

    if len(matches) != 1:
        names = ", ".join(str(calendar.name) for calendar in calendars)
        raise SystemExit(f"Нужен один календарь «Домашний». Доступны: {names or '—'}")

    now = datetime.now(timezone.utc)
    events = matches[0].search(
        start=now,
        end=now + timedelta(days=7),
        event=True,
        expand=True,
    )

    for event in events:
        for item in event.icalendar_instance.walk("VEVENT"):
            start = item.decoded("DTSTART")
            if isinstance(start, datetime) and start.tzinfo:
                start = start.astimezone(timezone(timedelta(hours=3)))
            print(f"{start:%d.%m.%Y %H:%M} | {item.get('SUMMARY', 'Без названия')}")

    if not events:
        print("На ближайшие семь дней событий нет.")