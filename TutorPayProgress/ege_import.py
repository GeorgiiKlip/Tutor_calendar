"""КЕГЭ importer for TutorPay Progress. Keep the verified Holst selection separate."""
import base64
import hashlib
import html
import json
import re
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from latex2mathml.converter import convert
from playwright.sync_api import sync_playwright, Error as BrowserError

PROJECT = Path(__file__).resolve().parents[1]
sys.path.append(str(PROJECT))
import ege_bank as bank

BASE = bank.BASE
ALL = tuple(range(1, 28))
FORMATS = {'.txt', '.csv', '.xls', '.xlsx', '.ods', '.doc', '.docx', '.odt',
           '.rtf', '.pdf', '.zip', '.png', '.jpg', '.jpeg', '.gif'}
IMAGE_HOSTS = {'kpolyakov.spb.ru', 'ucarecdn.com', 'sun9-40.userapi.com'}
IMG = re.compile(r"""(<img\b[^>]*?\ssrc\s*=\s*)(["'])(.*?)\2""", re.I | re.S)
ERRORS = (ValueError, KeyError, TypeError, OSError, BrowserError)
MATH = re.compile(r'\\\((.*?)\\\)|\\\[(.*?)\\\]', re.S)


def formula(match):
    latex = html.unescape(re.sub(r'<[^>]+>', '', match[1] or match[2] or '')).strip()
    try:
        return convert(latex, display='block' if match[2] else 'inline')
    except Exception as error:
        raise ValueError(f'Не удалось отобразить формулу {latex[:60]}') from error


def download(url):
    for attempt in range(3):
        try:
            return bank.download(url)
        except (requests.Timeout, requests.ConnectionError, requests.HTTPError) as error:
            if attempt == 2 or (error.response is not None and error.response.status_code < 500):
                raise
            print('Повторная загрузка', url, flush=True)


def parse_list(value, by_id=False):
    if by_id:
        value = re.sub(r'https?://(?:www\.)?kompege\.ru/task/?\?id=(\d+)', r'\1', value)
    result = {}
    for token in re.split(r'[,;\s]+', value.strip()):
        if not token:
            continue
        if by_id:
            token = token.removeprefix('KEGE-')
        if token.isdecimal() and 0 < int(token) < 2**31 and (by_id or int(token) in ALL):
            result[int(token)] = None
        elif not by_id and re.fullmatch(r'\d{1,2}[-–]\d{1,2}', token):
            a, b = map(int, re.split('[-–]', token))
            if 1 <= a <= b <= 27:
                result.update(dict.fromkeys(range(a, b+1)))
                continue
            raise ValueError(f'Некорректный диапазон {token}')
        else:
            raise ValueError(f'Проверьте ввод: {token}')
    if not result:
        raise ValueError('Укажите ID или ссылку' if by_id else 'Укажите номера от 1 до 27')
    return list(result)


def embed(match):
    url = html.unescape(match[3])
    if url.startswith('data:'):
        return match[0]
    url = urljoin(BASE, url)
    parts = urlsplit(url)
    if parts.scheme == 'https' and parts.netloc in IMAGE_HOSTS:
        response = requests.get(url, timeout=(10, 30), allow_redirects=False)
        response.raise_for_status()
        content = response.content
    else:
        content = download(url)
    mime = next((kind for sig, kind in [(b'\x89PNG', 'png'), (b'GIF8', 'gif'),
                (b'\xff\xd8', 'jpeg'), (b'RIFF', 'webp')] if content.startswith(sig)), None)
    if not mime:
        raise ValueError(f'Не удалось получить рисунок {parts.hostname}')
    return f'{match[1]}"data:image/{mime};base64,{base64.b64encode(content).decode()}"'


def task_year(t):
    comment = t.get('comment') or ''
    match = re.search(r'\b20\d\d\b|(?<=\.)\d\d\b(?!\.)', comment)
    return 2000 + int(match[0][-2:]) if match else int(t['createdAt'][:4])


def save(db, page, t, part):
    n, source = int(part['number']), int(t['taskId'])
    key = f'KEGE-{source}' + (f'-{n}' if part is not t else '')
    old = db.execute('SELECT * FROM tasks WHERE id=?', (key,)).fetchone()
    folder = bank.ROOT / key
    raw = t['text']
    if part is not t:
        raw = f'<b>Условие и вопрос №19</b>{raw}<hr><b>Задание №{n}</b>{part["text"]}'
    if not raw or not raw.strip():
        raise ValueError('Нет условия')
    answer = str(part.get('key') if part.get('key') is not None else '')
    files = list(t.get('files') or [])
    if part is not t:
        files.extend(part.get('files') or [])
    names = []
    card = key + '.png'
    with tempfile.TemporaryDirectory(dir=bank.ROOT) as temp:
        stage = Path(temp)
        # Match the pilot hash so unchanged verified solutions stay valid.
        digest = hashlib.sha256(raw.encode())
        for i, f in enumerate(files):
            ext = Path(f.get('name') or urlsplit(f['url']).path).suffix.lower()
            if ext not in FORMATS:
                raise ValueError(f'Неизвестный формат файла: {ext}')
            name = key + (f'_{i+1}' if i else '') + ext
            if len(files) > 1 and not (old and old['holst_board_id']):
                stem = re.sub(r'[^\w-]', '_', Path(f.get('name') or '').stem)[:48]
                name = f'{key}_{i+1}_{stem}{ext}'
            data = download(urljoin(BASE, f['url']))
            if not data or data.lstrip().lower().startswith((b'<!doctype html', b'<html')):
                raise ValueError(f'Не удалось загрузить {name}')
            if ext in {'.xlsx', '.docx', '.ods', '.odt', '.zip'} and not data.startswith(b'PK'):
                raise ValueError(f'Повреждён файл {name}')
            (stage / name).write_bytes(data)
            digest.update(data)
            names.append(name)
        digest.update(answer.encode())
        markup = IMG.sub(embed, raw)
        if markup != raw:
            digest.update(markup.encode())
        if old and old['holst_board_id'] and old['content_hash'] != digest.hexdigest():
            raise ValueError('Задание на доске изменилось, сохранена проверенная версия')
        ordinal = (bank.board_number(db, old['holst_board_id'], key)
                   if old and old['holst_board_id'] else None)
        bank.CARD_TITLES.setdefault(n, f'№{n} · КЕГЭ')
        condition = bank.render(page, '<style>pre{white-space:pre-wrap}table{max-width:100%}'
                                'math{font-family:"Cambria Math",math}</style>'
                                + MATH.sub(formula, markup), stage / card, n, ordinal)
        year = task_year(t)
        values = dict(id=key, exam_number=n, block=bank.BLOCK.get(n, f'№{n}'),
                      subtype=old['subtype'] if old else '', difficulty=t.get('difficulty'),
                      source='КЕГЭ', source_id=source if part is t else None,
                      source_url=f'{BASE}/task?id={source}', origin=t.get('comment') or '',
                      year=year, is_actual=year >= 2025, condition=condition,
                      original_html=raw, card_path=card, attachments=json.dumps(names),
                      answer=answer, content_hash=digest.hexdigest(), updated_at=t.get('updatedAt'))
        info = dict(values, parent_id=source, table=part.get('table'),
                    files=[dict(f, local=name) for f, name in zip(files, names)])
        (stage / 'task.json').write_text(json.dumps(info, ensure_ascii=False, indent=2), 'utf8')
        folder.mkdir(exist_ok=True)
        with db:
            if old and old['content_hash'] != values['content_hash']:
                db.execute('UPDATE tasks SET ai_solution_path=NULL,solution_verified=0 WHERE id=?', (key,))
            columns = ','.join(values)
            params = ','.join(':'+k for k in values)
            updates = ','.join(f'{k}=excluded.{k}' for k in values if k != 'id')
            db.execute(f'INSERT INTO tasks ({columns}) VALUES ({params}) ON CONFLICT(id) DO UPDATE SET {updates}', values)
            for path in stage.iterdir():
                path.replace(folder / path.name)
    return key


def collect(values, by_id=False, limit=5, origin='', current=False):
    groups = {}
    for value in values:
        parent = 19 if not by_id and value in (20, 21) else value
        groups.setdefault(parent, []).append(value)
    saved, failed = [], 0
    with closing(bank.connect()) as db, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(device_scale_factor=2, java_script_enabled=False)
        page.route('**/*', lambda route: route.abort())
        for parent, numbers in groups.items():
            path = str(parent) if by_id else f'number/{parent}'
            print('Загрузка', 'ID' if by_id else '№', *numbers, flush=True)
            try:
                data = json.loads(download(f'{BASE}/api/v1/task/{path}'))
                if by_id:
                    if not isinstance(data, dict) or data.get('taskId') != parent or data.get('hide'):
                        raise ValueError('Нет доступного задания')
                    data = [data]
                if not isinstance(data, list) or not data:
                    raise ValueError('Пустой каталог')
            except ERRORS as error:
                failed += 1
                print(f'{parent}: {error}', flush=True)
                continue
            counts = dict.fromkeys(numbers, 0)
            for t in data:
                try:
                    if t.get('hide') or (current and task_year(t) < 2025):
                        continue
                    if origin.casefold() not in (t.get('comment') or '').casefold():
                        continue
                    for part in [t, *(t.get('subTask') or [])]:
                        n = int(part['number'])
                        if not by_id and (n not in counts or limit and counts[n] >= limit):
                            continue
                        try:
                            key = save(db, page, t, part)
                        except ERRORS as error:
                            failed += 1
                            print(f'№{n} ID {t.get("taskId")}: {error}', flush=True)
                            continue
                        saved.append(key)
                        print(f'№{n} · {key}', flush=True)
                        if not by_id:
                            counts[n] += 1
                except ERRORS as error:
                    failed += 1
                    print(f'{parent}: {error}', flush=True)
                if not by_id and limit and min(counts.values()) >= limit:
                    break
            if not by_id:
                print(' · '.join(f'№{n}: {count}' for n,count in counts.items()), flush=True)
        browser.close()
    if saved:
        (bank.ROOT / 'last-import.json').write_text(json.dumps(saved, indent=2), 'utf8')
    print(f'Сохранено: {len(saved)} · Ошибок: {failed}', flush=True)
    return 1 if failed or not saved else 0



def main():
    from PySide6.QtCore import QProcess, QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                                   QLineEdit, QComboBox, QCheckBox, QPushButton, QPlainTextEdit,
                                   QSpinBox, QGroupBox, QListWidget, QTabWidget)

    app = QApplication(sys.argv)
    win = QWidget()
    win.setWindowTitle('Банк заданий ЕГЭ · TutorPay Progress')
    layout = QVBoxLayout(win)
    tabs = QTabWidget()
    layout.addWidget(tabs)
    filters = QWidget()
    form = QVBoxLayout(filters)
    tabs.addTab(filters, 'По номерам ЕГЭ')
    number = QComboBox()
    number.setEditable(True)
    number.setInsertPolicy(QComboBox.NoInsert)
    number.addItems(['1-27', '19-21', '1, 9', *map(str, ALL)])
    number.setCurrentText('1')
    form.addWidget(QLabel('Номера от 1 до 27 · можно ввести, например, 3, 9, 17-21'))
    form.addWidget(number)
    row = QHBoxLayout()
    row.addWidget(QLabel('Максимум на каждый номер'))
    limit = QSpinBox()
    limit.setRange(0, 100000)
    limit.setSpecialValueText('Все')
    limit.setValue(5)
    row.addWidget(limit)
    row.addWidget(QLabel('0 — весь каталог номера'))
    form.addLayout(row)
    origin = QLineEdit()
    origin.setPlaceholderText('Источник, например ЕГКР · необязательно')
    form.addWidget(origin)
    current = QCheckBox('Только с 2025 года')
    form.addWidget(current)
    direct = QWidget()
    id_layout = QVBoxLayout(direct)
    tabs.addTab(direct, 'По ID или ссылке')
    id_layout.addWidget(QLabel('ID через запятую или ссылки вида https://kompege.ru/task?id=33418'))
    ids = QLineEdit()
    ids.setPlaceholderText('Например, 33412, 33418')
    id_layout.addWidget(ids)
    id_layout.addWidget(QLabel('Для общей задачи по теории игр сохраняются три карточки №19–21.'))
    id_layout.addStretch()
    run = QPushButton('Загрузить задания')
    layout.addWidget(run)
    log = QPlainTextEdit()
    log.setReadOnly(True)
    log.setMaximumBlockCount(1500)
    layout.addWidget(log)
    title = QLabel()
    layout.addWidget(title)
    target = QLabel()
    target.setWordWrap(True)
    layout.addWidget(target)
    results = QListWidget()
    layout.addWidget(results)
    actions = QWidget()
    controls = QHBoxLayout(actions)
    controls.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(actions)
    publish = QPushButton('Выложить на Holst')
    analyze = QPushButton('Разобрать по подтипам · Codex')
    publishing = QHBoxLayout()
    publishing.addWidget(analyze)
    publishing.addWidget(publish)
    layout.addLayout(publishing)
    folder = QPushButton('Открыть папку банка')
    layout.addWidget(folder)
    pilot = QGroupBox('Архив Holst · только 10 заданий №1 и №9')
    buttons = QHBoxLayout(pilot)
    layout.addWidget(pilot)
    process = QProcess(win)
    process.setProcessChannelMode(QProcess.MergedChannels)

    def show_results():
        results.clear()
        target.hide()
        path = bank.ROOT / 'last-import.json'
        if path.exists():
            results.addItems(json.loads(path.read_bytes()))
        title.setText(f'Последняя загрузка · {results.count()} заданий · двойной щелчок открывает папку')
        actions.setEnabled(results.count() > 0)
        analyze.setEnabled(results.count() > 0)
        publish.setEnabled(False)
        if results.count() and (bank.ROOT/'progress-topics.json').exists():
            import ege_topics, ege_publish
            try:
                with closing(bank.connect()) as db:
                    rows, topics = ege_topics.plan(db, bank.ROOT)
                mapping = ege_publish.boards(bank.ROOT)
                rows.sort(key=lambda r:(r['exam_number'],topics[r['id']],r['difficulty'] or 0,r['id']))
                ready = 0
                for i, row in enumerate(rows):
                    key, n = row['id'], row['exam_number']
                    has_solution = ((bank.ROOT/key/'progress-solution.txt').is_file() or
                                    (row['solution_verified'] and row['ai_solution_path'] and
                                     (bank.ROOT/key/row['ai_solution_path']).is_file()))
                    ready += int(bool(has_solution))
                    suffix = '' if has_solution else '   ·   без решения'
                    results.item(i).setText(f'{key}   ·   №{n}   ·   {topics[key]}{suffix}')
                    results.item(i).setToolTip(mapping[n][1] + '\n' + row['condition'][:500])
                names = list(dict.fromkeys(mapping[r['exam_number']][1] for r in rows))
                destination = names[0] if len(names)==1 else f'Досок: {len(names)}'
                target.setText(f'Holst · {destination}   |   Файлы решений: {ready} из {len(rows)}')
                target.setToolTip('\n'.join(names))
                target.show()
                publish.setText('Выложить на Holst' if ready == len(rows) else f'Выложить на Holst ({len(rows)-ready} без решения)')
                title.setText(f'Заданий: {len(rows)}   ·   Подтипов: {len(set((r["exam_number"],topics[r["id"]]) for r in rows))}   ·   Двойной щелчок открывает папку')
                publish.setEnabled(True)
            except (ValueError, KeyError, OSError) as exc:
                log.appendPlainText(str(exc))

    def start(action):
        if action == '--collect':
            by_id = tabs.currentIndex() == 1
            try:
                values = parse_list(ids.text() if by_id else number.currentText(), by_id)
            except ValueError as error:
                log.setPlainText(str(error))
                return
            args = [__file__, action, json.dumps([values, by_id, limit.value(),
                    '' if by_id else origin.text().strip(), not by_id and current.isChecked()])]
        elif action in ('--solve', '--check', '--ai', '--topics', '--publish'):
            args = [__file__, action]
        else:
            args = [bank.__file__, action]
        log.clear()
        if action in ('--prepare', '--verify', '--holst'):
            log.appendPlainText('Архив Holst · №1 и №9 · уже готовые решения пропускаются при создании')
        for widget in (tabs, run, pilot, actions, analyze, publish):
            widget.setEnabled(False)
        process.start(sys.executable, ['-X', 'utf8', '-u', *args])

    def finished(code, *_):
        for widget in (tabs, run, pilot):
            widget.setEnabled(True)
        show_results()
        if code:
            log.appendPlainText('Выполнено не полностью. Подробности выше.')

    for label, action in [('Решить локально', '--solve'), ('Дополнить · Codex CLI', '--ai'),
                          ('Проверить ответы', '--check')]:
        button = QPushButton(label)
        button.clicked.connect(lambda checked=False, a=action: start(a))
        if action == '--ai':
            button.setToolTip('Отправить в Codex CLI карточки без локального решения и без вложений')
        controls.addWidget(button)
    for label, action in [('Решить архив', '--prepare'), ('Проверить архив', '--verify'),
                          ('Синхронизировать архив', '--holst')]:
        button = QPushButton(label)
        button.clicked.connect(lambda checked=False, a=action: start(a))
        buttons.addWidget(button)
    def read_log():
        while process.canReadLine():
            log.appendPlainText(bytes(process.readLine()).decode('utf8', 'replace').rstrip())

    process.readyReadStandardOutput.connect(read_log)
    process.finished.connect(finished)
    process.errorOccurred.connect(lambda _: finished(1))
    analyze.clicked.connect(lambda: start('--topics'))
    publish.clicked.connect(lambda: start('--publish'))
    run.clicked.connect(lambda: start('--collect'))
    folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(bank.ROOT))))
    results.itemDoubleClicked.connect(lambda item: QDesktopServices.openUrl(
        QUrl.fromLocalFile(str(bank.ROOT / item.text().split()[0]))))
    show_results()
    win.resize(640, 740)
    win.show()
    return app.exec()


if __name__ == '__main__':
    if sys.argv[1:2] == ['--publish']:
        import ege_publish
        with closing(bank.connect()) as db:
            ege_publish.sync(db, bank.ROOT)
        sys.exit(0)
    if sys.argv[1:2] == ['--topics']:
        import ege_topics
        with closing(bank.connect()) as db:
            ege_topics.classify(db, bank.ROOT)
        sys.exit(0)
    if sys.argv[1:2] in (['--solve'], ['--check'], ['--ai']):
        import ege_answers
        with closing(bank.connect()) as db:
            sys.exit(ege_answers.process(db, bank.ROOT, sys.argv[1]))
    if sys.argv[1:2] == ['--collect']:
        sys.exit(collect(*json.loads(sys.argv[2])))
    sys.exit(main())
