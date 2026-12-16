"""Run Telegram operations in the existing isolated Telethon environment."""
import asyncio
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path.home() / "Documents/Codex/2026-12-12/new-chat-3"
PYTHON = ROOT / "work/telethon-env/Scripts/python.exe"
LOGIN = ROOT / "outputs/telegram-login.cmd"
STATE = ROOT / "work/telegram-private"


def destination(url):
    m = re.fullmatch(r"https://t\.me/(?:c/(\d+)(?:/\d+)?|([a-zA-Z][\w]{0,31}))(?:/)?", url or "", re.ASCII)
    if not m:
        raise ValueError("Укажите в «Ссылках» @username или ссылку t.me/c/… на чат.")
    return int("-100"+m[1]) if m[1] else "@"+m[2]


def request(url, peer=None, pages=None):
    destination(url)
    if not PYTHON.is_file():
        raise ValueError("Не найдено окружение Telethon.")
    if not all((STATE / file).is_file() for file in ("api.json", "account.session")):
        return dict(login=True, message="Войдите в Telegram, затем нажмите «Обновить».")
    payload = json.dumps(dict(url=url, peer=peer, pages=pages)).encode()
    try:
        process = subprocess.run([str(PYTHON), __file__], input=payload, capture_output=True,
                                 timeout=150 if pages else 35, creationflags=subprocess.CREATE_NO_WINDOW)
        result = json.loads(process.stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        raise ValueError("Нет подтверждения от Telegram. Проверьте чат перед повтором.") from None
    if "error" in result:
        raise ValueError(result["error"])
    return result


async def run(data):
    import base64
    from io import BytesIO
    from telethon import TelegramClient, types, utils
    target = destination(data["url"])
    config = json.loads((STATE / "api.json").read_text(encoding="utf8"))
    client = TelegramClient(str(STATE / "account"), **config, request_retries=0, connection_retries=1)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            return dict(login=True, message="Войдите в Telegram, затем нажмите «Обновить».")
        if isinstance(target, int):
            entity = next((d.entity for d in await client.get_dialogs() if d.id == target), None)
        else:
            entity = await client.get_entity(target)
        if isinstance(entity, types.User) and not entity.bot and not entity.deleted:
            kind = "Личный чат"
        elif isinstance(entity, types.Channel) and entity.megagroup and not entity.left:
            kind = "Группа"
        else:
            return dict(error="Не найден личный чат или доступная группа Telegram.")
        peer = str(utils.get_peer_id(entity))
        if not data["pages"]:
            return dict(peer=peer, message=kind+" · "+utils.get_display_name(entity))
        if peer != data["peer"]:
            return dict(error="Получатель изменился. Откройте предпросмотр заново.")
        files = []
        for i, page in enumerate(data["pages"], 1):
            stream = BytesIO(base64.b64decode(page, validate=True))
            stream.name = f"homework-{i}.png"
            files.append(stream)
        if len(files) == 1:
            messages = [await client.send_file(entity, files[0], force_document=True)]
        else:
            messages = await client.send_file(entity, files, force_document=True)
        if len(messages) != len(files) or not all(m and m.id for m in messages):
            return dict(error="Не все страницы подтверждены. Проверьте чат.")
        return dict(sent=len(messages))
    finally:
        await client.disconnect()


if __name__ == "__main__":
    data = json.load(sys.stdin.buffer)
    try:
        result = asyncio.run(run(data))
    except Exception as exc:
        hint = "Проверьте чат перед повтором." if data["pages"] else "Проверьте ссылку и подключение."
        result = dict(error=f"Telegram · {type(exc).__name__}. {hint}")
    print(json.dumps(result))
