"""Export numbered text and image tasks from the latest homework frame."""
from html.parser import HTMLParser
from contextlib import closing
from io import BytesIO
import re
import sqlite3
from pathlib import Path

from PIL import Image, ImageOps, ImageDraw, ImageFont
from PySide6.QtCore import QMimeData
from PySide6.QtGui import QGuiApplication, QImage

from . import holst


READ = r"""
const frames=[];
for(const f of holst.board.findAll(n=>n.type==="frame")){
    const m=f.label.match(/^Домашнее задание\s*·\s*(\d\d)\.(\d\d)\.(\d{4}) (\d\d):(\d\d)/i);
    if(m) frames.push({f,date:+(m[3]+m[2]+m[1]+m[4]+m[5])});
}
frames.sort((a,b)=>b.date-a.date);
if(!frames.length) return {problem:"Нет фрейма «Домашнее задание» с датой занятия."};
if(frames.length>1 && frames[0].date===frames[1].date)
    return {problem:"Несколько фреймов ДЗ с одинаковой последней датой."};
const f=frames[0].f;
if(f.contentHidden) return {problem:"Откройте содержимое последнего ДЗ в Холсте."};
const cards=f.findAll(n=>n.type==="image" || n.type==="text").map(n=>{
    const pos={id:n.id,x:n.absoluteBounds.x,y:n.absoluteBounds.y};
    return n.type==="text" ? {...pos,html:n.richText}
        : {...pos,name:n.name,crop:n.crop,angle:n.rotation};
});
return {cards,label:f.label};
"""


def condition(raw, card):
    name = card["name"]
    match = re.match(r"^(\d{1,2})\.\d+\.\d+(?=\s|\.png$|$)", name)
    kege = re.fullmatch(r"KEGE-\d+(?:-2[01])?\.png", name)
    if not (match or kege) or card.get("crop") or card.get("angle"):
        raise ValueError(f"Не удалось распознать целую карточку задания «{name}».")
    with Image.open(BytesIO(raw)) as source:
        im = source.convert("RGB")
    w, h = im.size
    if kege:
        # ege_bank.render uses 876 CSS pixels with the title above the body.
        db = Path(__file__).resolve().parents[2] / "data/ege/ege_tasks.sqlite3"
        with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)) as conn:
            row = conn.execute("SELECT exam_number FROM tasks WHERE id=?", (name[:-4],)).fetchone()
        if not row:
            raise ValueError(f"В банке нет номера ЕГЭ для {name}.")
        return row[0], im.crop((0, round(w*68/876), w, h))
    # In the printed format the answer occupies a separate right column
    # below a thin horizontal rule. Find the gutter before removing it.
    gray = im.convert("L")
    band = gray.crop((w//8, 0, 7*w//8, min(h, w//7)))
    lines = [i for i,v in enumerate(band.resize((1, band.height), Image.Resampling.BOX).getdata())
             if v < 249 and i > w*.025 and band.crop((0,i,band.width,i+1)).getextrema()[1] < 254]
    if lines and gray.crop((int(w*.78), 0, w, min(lines))).getextrema()[0] < 225:
        top = min(lines)+max(4,w//300)
        mask = gray.crop((0,top,w,h)).point(lambda c: 255 if c<210 else 0)
        gap = next((x for x in range(int(.86*w),int(.815*w),-1)
                    if not mask.crop((x,0,x+w//100,mask.height)).getbbox()), None)
        if gap is None:
            raise ValueError(f"Не удалось отделить ответ в «{name}».")
        im = im.crop((0,top,gap,h))
    elif re.search(r"·\s*№?\d+\.png$", name):
        raise ValueError(f"Не удалось определить границы условия «{name}».")
    return int(match[1]), im


class TaskText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.chunks = []

    def handle_starttag(self, tag, attrs):
        if tag in ("div", "p", "br", "li"):
            self.chunks.append("\n")
        if tag == "li":
            self.chunks.append("• ")

    def handle_data(self, data):
        self.chunks.append(data)


def text_tasks(html):
    parser = TaskText()
    parser.feed(html)
    parser.close()
    text = "\n".join(" ".join(line.split()) for line in "".join(parser.chunks).splitlines())
    heading = re.compile(r"^(?:Задание\s*№?|Задача\s*№?|№) *(\d+)(?!\d) *[.):–—-]? *", re.I | re.M)
    headings = list(heading.finditer(text))
    for i, match in enumerate(headings):
        end = headings[i+1].start() if i+1 < len(headings) else len(text)
        body = re.split(r"(?im)(?:^|\s)(?:• *)?(?:ответы?|решение|пояснение|подсказка)(?= *[:.–—-]| *$)",
                        text[match.end():end], maxsplit=1)[0].strip()
        if not body:
            raise ValueError(f"Нет условия у задания № {match[1]}.")
        yield int(match[1]), render_text(body)


def render_text(body):
    font = ImageFont.truetype("arial.ttf", 36)
    lines = []
    for paragraph in body.splitlines():
        line = ""
        indent = "   " if paragraph.startswith("•") else ""
        for word in paragraph.split():
            candidate = line + " " + word if line else word
            if font.getlength(candidate) > 1480:
                if line:
                    lines.append(line)
                candidate = indent + word
                if font.getlength(candidate) > 1480:
                    raise ValueError("Слишком длинная строка в условии задания.")
            line = candidate
        if line:
            lines.append(line)
    image = Image.new("RGB", (1488, len(lines)*49+12), "white")
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(lines):
        draw.text((3, index*49+2), line, font=font, fill="black")
    return image


def tasks(client, cards):
    for card in sorted(cards, key=lambda c:(c["y"], c["x"])):
        if "html" in card:
            yield from text_tasks(card["html"])
        else:
            yield condition(client.image(card["id"]), card)


def pages(client, cards):
    if not cards:
        raise ValueError("В последнем домашнем задании нет карточек.")
    result, parts, height = [], [], 0

    font = ImageFont.truetype("arial.ttf", 40)
    body_top = 84
    card_spacing = body_top + 32

    def flush():
        page = Image.new("RGB", (1536, height), "white")
        draw = ImageDraw.Draw(page)
        y = 0
        for number, body in parts:
            bottom = y + body.height + card_spacing
            draw.rounded_rectangle((12, y+10, 1523, bottom-11), radius=16,
                                   outline="#c4cbd3", width=3)
            draw.text((36,y+24), f"№ {number}", font=font, fill="black")
            page.paste(body, (36,y+body_top))
            y = bottom
        result.append(QImage(page.tobytes(),1536,height,1536*3,QImage.Format_RGB888).copy())

    for number, im in tasks(client, cards):
        box = ImageOps.invert(im.convert("L")).point(lambda v: 255 if v>35 else 0).getbbox()
        if not box:
            raise ValueError("Пустое изображение задания. Проверьте загрузку доски.")
        im = im.crop(box)
        im.thumbnail((1464,4000-card_spacing))
        size = im.height+card_spacing
        if parts and height+size>4000:
            flush()
            parts, height = [], 0
        parts.append((number,im))
        height += size
    if not parts:
        raise ValueError("Не нашёл заданий. Начните текст с «Задание 3.» или «№ 3».")
    flush()
    return result


def collect(board):
    with closing(holst.Desktop()) as client:
        client.connect(board)
        data = client.run(READ, "Последнее домашнее задание")
        return pages(client,data["cards"])


def encode(page):
    from PySide6.QtCore import QBuffer, QIODevice
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    if not page.save(buf,"PNG"):
        raise ValueError("Не удалось сформировать PNG.")
    return buf.data()


def copy(page):
    mime = QMimeData()
    mime.setImageData(page)
    mime.setData("image/png",encode(page))
    QGuiApplication.clipboard().setMimeData(mime)
