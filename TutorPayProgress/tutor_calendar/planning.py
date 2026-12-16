"""Ordered curricula and deterministic constraints for lesson recommendations."""
import re
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

KEGE = r"KEGE-\d+(?:-2[01])?"
NUMBER = r"\d+(?:[.-]\d+)*[а-яa-z]?"
GRADES = ["Без оценки", "Легко", "Средне", "Сложно"]


def read_plan(path):
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".docx":
        with ZipFile(path) as archive:
            root = ElementTree.fromstring(archive.read("word/document.xml"))
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        def content(node):
            return "".join(t.text or "" for t in node.iter(ns+"t"))
        lines = []
        for node in root.find(ns+"body"):
            if node.tag == ns+"p":
                lines.append(content(node))
            for row in node.iter(ns+"tr"):
                lines.append(" | ".join(map(content, row.findall(ns+"tc"))))
        return "\n".join(lines)
    if ext == ".xlsx":
        import openpyxl
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            return "\n".join(" | ".join("" if x is None else str(x) for x in row).rstrip(" |")
                             for sheet in book for row in sheet.values)
        finally:
            book.close()
    if ext == ".pdf":
        from PySide6.QtPdf import QPdfDocument
        pdf = QPdfDocument(None)
        pdf.load(str(path))
        return "\n".join(pdf.getAllText(i).text() for i in range(pdf.pageCount()))
    try:
        return path.read_text("utf-8-sig")
    except UnicodeError:
        return path.read_text("cp1251")


def table_lines(raw):
    """Recognize common column headings, including merged section cells."""
    aliases = {
        "n": ("№", "номер", "номер задания", "№ задания", "индекс", "код"),
        "title": ("название", "название задания", "задание", "задача"),
        "section": ("раздел", "глава"),
        "topic": ("тема", "тема задания"),
        "sub": ("подтема",),
        "condition": ("условие", "текст задания"),
        "method": ("комментарий", "примечание", "методический комментарий"),
        "url": ("ссылка", "url"),
    }
    columns = {}
    headings = ["", "", ""]
    for line in raw.splitlines():
        cells = [x.strip() for x in line.replace("\t","|").split("|")]
        keys = [x.lower() for x in cells]
        found = {key:keys.index(word) for key,words in aliases.items() for word in words if word in keys}
        if "n" in found and len(found)>1:
            columns = found
            headings = ["", "", ""]
            continue
        if not columns:
            yield line
            continue
        row = {k: cells[i] if i<len(cells) else "" for k,i in columns.items()}
        for i,k in enumerate(("section","topic","sub")):
            if row.get(k) and row[k]!=headings[i]:
                headings[i:] = [row[k]]+[""]*(2-i)
        if row.get("n"):
            yield " | ".join([row["n"],row.get("title","")," / ".join(filter(None,headings)),
                             row.get("condition",""),row.get("method",""),row.get("url","")])


def parse(raw):
    tasks = {}
    headings = ["", "", ""]
    for line in table_lines(raw):
        line = line.strip().strip("•# ").replace("\t", "|")
        if not line:
            continue
        header = re.match(r"^(раздел|тема|подтема)\b[:\s]*(.*)", line, re.I)
        if header and "|" not in line:
            i = ["раздел", "тема", "подтема"].index(header[1].lower())
            headings[i:] = [header[2]] + [""]*(2-i)
            continue
        m = re.fullmatch(rf"(?:задани[ея]\s*|задача\s*)?№?\s*({NUMBER})(?=$|[\s.):|–—-])[\s.):–—-]*(.*)", line, re.I)
        if not m:
            if "|" not in line:
                if tasks and not line.endswith(":"):
                    list(tasks.values())[-1]["condition"] += " " + line
                else:
                    headings[1:] = [line.rstrip(":"), ""]
            continue
        n, tail = m.groups()
        if n in tasks:
            raise ValueError(f"Повтор номера {n}. Используйте уникальные индексы.")
        title, topic, condition, method, url = ([x.strip() for x in tail.lstrip("|").split("|", 4)] + [""]*5)[:5]
        tasks[n] = dict(n=n, title=title, topic=topic or " / ".join(filter(None, headings)),
                        condition=condition, method=method, url=url if re.match("^https?://", url) else "")
    return tasks


def formatted(tasks):
    return "\n".join(" | ".join(t.values()).rstrip(" |") for t in tasks.values())


def extract(summary):
    work = re.split("домашнее задание|что повторить|д/з", summary, flags=re.I)[0]
    for line in work.splitlines():
        if re.search("не реш|не выполн|не приступ|не разбира|оставил[аи]? на", line, re.I):
            continue
        hits = list(re.finditer(rf"(?:№\s*|задание\s+|задача\s+|(?=\b\d+\.\d+\.)|(?=\bKEGE-))({KEGE}|{NUMBER})\b", line, re.I))
        for i, hit in enumerate(hits):
            part = line[hit.end():hits[i+1].start() if i+1<len(hits) else None].lower()
            grade = next((j for j, p in enumerate(["легко|🟢|зел[её]н", "средн|🟡|🟠|оранж", "сложно|🔴|красн"],1)
                          if re.search(p, part)), 0)
            if grade or re.search("решил|решен|выполн|разобра|решён|решали", line, re.I):
                yield hit[1].upper() if hit[1].upper().startswith("KEGE-") else hit[1], grade


def recommend(tasks, history, note="", position="", skip=(), summary="", profile="", baseline=None):
    actual = {a["n"]:a["grade"] for a in history}
    last = {**(baseline or {}), **actual}
    available = [n for n in tasks if n not in skip]
    pending = [n for n in available if n not in last]
    known = set(tasks) if tasks else set(last)
    refs = re.findall(rf"(?:№\s*|задани\w*\s+|задач\w*\s+|начать с\s+)({NUMBER})\b", note, re.I)
    direct = bool(re.search("нач|затем|верн|повтор|следующ|сначала|разобр|перей|продолж|закреп", note, re.I))
    order = list(dict.fromkeys(n for n in refs if n in known)) if direct else []
    hold = bool(re.search("не (?:переход|идти|начин|брать)|без нов", note, re.I))
    if re.search("пропуст|пропуск|не разбир", note, re.I) and not re.search("нач|затем|верн", note, re.I):
        pending = [n for n in pending if n not in refs]
        available = [n for n in available if n not in refs]
        order, direct = [], False
    previous = next((a["n"] for a in reversed(history) if a["n"] in tasks), "")
    topic = lambda n: tasks.get(n, {}).get("topic","")
    anchor = order[0] if order else previous
    if hold:
        available = [n for n in available if n==anchor or (topic(anchor) and topic(n)==topic(anchor))]
        pending = [n for n in pending if n in available]
    review = {n:("Последняя попытка была сложной. Разберите первый ошибочный шаг."
                 if n in actual else "Низкая оценка понимания в Excel. Проверьте ход решения.")
              for n in last if last[n]==3 and (n in available or not tasks)}
    for n in last:
        if last[n]==2 and (n in available or not tasks) and not any(topic(n) and topic(n)==topic(k) for k in pending[:2]):
            review[n] = "Средняя сложность. Проверьте решение без подсказки."
    primary, reason = "", ""
    if order:
        primary, reason = order[0], "Прямое указание преподавателя"
    elif direct and refs:
        reason = "Номер из комментария отсутствует в плане. Уточните задание."
    elif position in available:
        primary, reason = position, "Позиция выбрана вручную"
    elif review and (not pending or any(last[n]==3 and topic(n)!=topic(pending[0]) for n in review)):
        primary = next((n for n in review if last[n]==3), next(iter(review)))
        reason = review[primary]
    elif pending:
        primary = pending[0]
        reason = "Первое неизученное задание по порядку плана"
        if previous and last[previous]==2 and topic(previous)==topic(primary):
            reason = "Закрепите материал после попытки средней сложности"
    elif not tasks:
        reason = "Загрузите план для точного выбора задания."
    else:
        reason = "Нет доступных новых заданий. Проверьте ограничения и план."
    def label(n):
        t = tasks.get(n,{})
        return f"№ {n}" + (" — "+t["title"] if t.get("title") else "")
    sequence = order[:] if order else list(review)
    if primary and primary not in sequence:
        sequence.append(primary)
    if order:
        for n in order[1:]:
            review[n] = "По указанию преподавателя"
    if not primary:
        sequence = []
    indices = {n:i for i,n in enumerate(tasks)}
    rest = [n for n in pending if n not in sequence and primary in tasks and
            indices[n]>indices[primary] and
            (not review or topic(n)==topic(primary))]
    if rest and not order and topic(rest[0])==topic(primary):
        sequence.append(rest.pop(0))
    steps = [("Повторить " if n in review else "Разобрать " if n==primary else "Закрепить на ")+label(n)
             for n in sequence]
    if not steps and history and not note:
        steps = [f"Проверить понимание последнего решения № {history[-1]['n']} и обсудить вопросы."]
    if not steps:
        steps = [note or "Обсудить прошлое занятие и проверить понимание материала."]
    if not tasks and primary:
        reason += " Загрузите план, чтобы продолжить по порядку."
    detail = tasks.get(primary, {})
    status = {n: ("▶ Следующее" if n==primary else "⏭ Пропущено" if n in skip else
                  "↻ Повторить" if n in review else "✓ Выполнено" if n in last else "⏳ Не изучали") for n in tasks}
    focus = re.split("что повторить", summary, flags=re.I)
    tips = [note, detail.get("method"), focus[-1].strip(" :\n") if len(focus)>1 else "", profile]
    if previous and last[previous]==1 and any(a["n"]==previous and a["grade"]==3 for a in history):
        tips.append(f"№ {previous} теперь даётся легко. Можно двигаться дальше.")
    return dict(primary=primary, heading=label(primary) if primary else "Уточнить следующий шаг",
                reason=reason, topic=topic(primary), detail=detail, status=status,
                review="\n".join(label(n)+" · "+why for n,why in review.items()) or "Нет обязательных повторений",
                steps=steps, extra="\n".join(map(label,rest[:3])) or "По результатам основной части",
                tips="\n".join(filter(None,tips)) or "Попросите объяснить ход решения.",
                previous=label(history[-1]["n"]) if history else "", sequence=sequence)

