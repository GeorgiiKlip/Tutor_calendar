"""КЕГЭ pilot. Run without arguments for the Tutor Calendar settings window."""
import hashlib
import html
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from playwright.sync_api import sync_playwright
from tutor_calendar.holst import Desktop, codex_path

ROOT = Path(__file__).resolve().parent / "data" / "ege"
BASE = "https://kompege.ru"
BLOCK = {1: "Блок 3. Графы и поиск информации (1, 10)",
         9: "Блок 1. Таблицы (3, 9, 18, 22)"}
LEVEL = ["Базовый", "Средний", "Сложный", "Гроб"]


def connect():
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(ROOT / "ege_tasks.sqlite3")
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS tasks(
        id TEXT PRIMARY KEY, exam_number INTEGER, block TEXT, subtype TEXT, difficulty INTEGER,
        source TEXT, source_id INTEGER UNIQUE, source_url TEXT, origin TEXT, year INTEGER,
        is_actual INTEGER, condition TEXT, original_html TEXT, card_path TEXT, attachments TEXT,
        answer TEXT, ai_solution_path TEXT, solution_verified INTEGER DEFAULT 0,
        holst_board_id TEXT, holst_object_ids TEXT, content_hash TEXT, updated_at TEXT)""")
    return db


def download(url):
    for _ in range(4):
        host = urlsplit(url)
        if host.scheme != 'https' or not (host.hostname == 'kompege.ru' or
                                          (host.hostname or '').endswith('.kompege.ru')):
            raise ValueError(f"Внешний адрес файла: {host.hostname}")
        r = requests.get(url, timeout=(12, 45), allow_redirects=False)
        if not r.is_redirect:
            r.raise_for_status()
            return r.content
        url = urljoin(url, r.headers['Location'])
    raise ValueError("Слишком много перенаправлений")


def render(page, raw, path):
    page.set_content("""<!doctype html><meta charset="utf-8">
        <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
        <style>body{margin:0}article{width:820px;padding:28px;font:21px/1.45 'Times New Roman';
        overflow-wrap:anywhere}p{margin:0 0 10px}img{max-width:100%;height:auto}
        table{border-collapse:collapse}td,th{border:1px solid;padding:4px}</style><article>"""
        + raw + "</article>")
    card = page.locator("article")
    if not card.evaluate("e=>e.scrollWidth<=e.clientWidth && [...e.querySelectorAll('img')].every(i=>i.naturalWidth>0)"):
        raise ValueError("Изображение отсутствует или условие выходит за край")
    card.screenshot(path=path)
    return card.inner_text()


def collect(db, numbers=(1, 9), origin="", actual=True, refresh=False):
    ids = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(device_scale_factor=2, java_script_enabled=False)
        page.route("**/*", lambda route: route.abort())
        for n in numbers:
            cache = ROOT / f"catalog-{n}.json"
            if refresh or not cache.exists():
                data = download(f"{BASE}/api/v1/task/number/{n}")
                if not isinstance(json.loads(data), list):
                    raise ValueError("Неожиданный формат каталога")
                cache.write_bytes(data)
            tasks = json.loads(cache.read_bytes())
            print(f"№{n} · в каталоге {len(tasks)}", flush=True)
            count = 0
            for t in tasks:
                comment = t.get("comment") or ""
                year = int(t["createdAt"][:4])
                match = re.search(r'\b20\d\d\b|(?<=\.)(\d\d)\b(?!\.)', comment)
                if match:
                    year = 2000 + int(match[0][-2:])
                current = year >= 2025
                if (actual and not current) or origin.casefold() not in comment.casefold():
                    continue
                if t.get("hide") or not str(t["key"]).strip() or not t["text"]:
                    continue
                key = f"KEGE-{int(t['taskId'])}"
                folder = ROOT / key
                folder.mkdir(exist_ok=True)
                files = []
                for i, f in enumerate(t["files"]):
                    suffix = Path(f["name"]).suffix.lower()
                    if suffix not in (".xlsx", ".xls", ".ods", ".csv", ".txt"):
                        continue
                    p = folder / (key + (f"_{i+1}" if i else "") + suffix)
                    if not p.exists() or refresh:
                        content = download(urljoin(BASE, f["url"]))
                        if not content or (suffix == ".xlsx" and not content.startswith(b"PK")):
                            raise ValueError(f"Повреждён файл {p.name}")
                        p.write_bytes(content)
                    files.append(p.name)
                if (n == 9 and not files) or (n == 1 and "<img" not in t["text"]):
                    continue
                digest = hashlib.sha256(t["text"].encode())
                for name in files:
                    digest.update((folder / name).read_bytes())
                digest.update(str(t["key"]).encode())
                card = folder / (key + ".png")
                old = db.execute("SELECT * FROM tasks WHERE id=?", (key,)).fetchone()
                if not old or old["content_hash"] != digest.hexdigest() or not card.exists():
                    condition = render(page, t["text"], card)
                    subtype = ("Расстояния" if "длин" in condition.lower() else "Соответствие вершин") if n == 1 else (
                        "Повторения" if "повтор" in condition.lower() else "Сравнение чисел")
                    db.execute("""INSERT OR REPLACE INTO tasks
                        (id,exam_number,block,subtype,difficulty,source,source_id,source_url,origin,
                        year,is_actual,condition,original_html,card_path,attachments,answer,content_hash,updated_at)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (key,n,BLOCK[n],subtype,t["difficulty"],"КЕГЭ",t["taskId"],
                         f"{BASE}/task?id={t['taskId']}",comment,year,current,condition,t["text"],
                         card.name,json.dumps(files),str(t["key"]),digest.hexdigest(),t["updatedAt"]))
                    db.commit()
                ids.append(key)
                print(key, comment, flush=True)
                count += 1
                if count == 5:
                    break
        browser.close()
    (ROOT / "selection.json").write_text(json.dumps(ids))
    return ids


def main():
    from PySide6.QtCore import QProcess, QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QLineEdit,
                                   QComboBox, QCheckBox, QPushButton, QPlainTextEdit)
    app = QApplication(sys.argv)
    window = QWidget()
    window.setWindowTitle("Банк заданий ЕГЭ · КЕГЭ")
    layout = QVBoxLayout(window)
    number = QComboBox()
    number.addItems(["№1 и №9", "№1", "№9"])
    origin = QLineEdit()
    origin.setPlaceholderText("Фильтр источника, например Демоверсия")
    current = QCheckBox("Только с 2025 года")
    current.setChecked(True)
    run = QPushButton("Загрузить до 5 заданий каждого номера")
    log = QPlainTextEdit()
    log.setReadOnly(True)
    folder = QPushButton("Открыть папку с карточками")
    for widget in (number, origin, current, run, log, folder):
        layout.addWidget(widget)
    process = QProcess(window)
    process.setProcessChannelMode(QProcess.MergedChannels)
    process.readyReadStandardOutput.connect(lambda: log.appendPlainText(
        bytes(process.readAllStandardOutput()).decode("utf8", "replace").rstrip()))

    def start():
        run.setEnabled(False)
        process.start(sys.executable, ["-X", "utf8", __file__, "--collect",
                      str(number.currentIndex()), origin.text(), str(int(current.isChecked()))])

    def finished(code, status):
        run.setEnabled(True)
        log.appendPlainText("Ошибка загрузки" if code else "Готово")

    run.clicked.connect(start)
    process.finished.connect(finished)
    folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(ROOT))))
    window.resize(470, 390)
    window.show()
    return app.exec()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--collect"]:
        collect(connect(), [(1, 9), (1,), (9,)][int(sys.argv[2])], sys.argv[3],
                bool(int(sys.argv[4])), refresh=True)
    else:
        sys.exit(main())
