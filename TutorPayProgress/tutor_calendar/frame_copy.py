"""Copy whole catalogue frames with Holst Desktop's clipboard shortcuts."""
import json
from pathlib import Path
import re
from contextlib import closing

from . import holst, catalogue, holst_clipboard
from .call_links import title_key
from .reports.settings import STUDENT_NAMES

_boards_path = Path(__file__).resolve().parents[1] / "config/topic_boards.json"
BOARDS = json.loads(_boards_path.read_text(encoding="utf8")) if _boards_path.exists() else {}
TOPICS = dict(zip(BOARDS, ((1,4,7,11,10), (3,9,18,22), (2,5,6,16), (8,14,15),
                           (19,20,21), (13,17,24,25), (23,12,26,27))))


def source_for(number):
    if not re.fullmatch(r"\d{1,2}(?:\.\d+\.\d+)?", number):
        return ""
    return next((BOARDS[k] for k, topics in TOPICS.items() if int(number.split(".")[0]) in topics), "")


def is_catalogue(board):
    return board in BOARDS.values() or any(board == b for b, _ in catalogue.boards().values())


def destination(student, resources):
    keys = {title_key(student)} | {title_key(k) for k,v in STUDENT_NAMES.items() if v==student}
    boards = {holst.board_id(resources[k][0]) for k in keys if k in resources} - {""}
    if len(boards)!=1:
        raise ValueError("Проверьте привязку доски Holst в карточке занятия ученика.")
    board = boards.pop()
    if is_catalogue(board):
        raise ValueError("У ученика указана доска каталога. Укажите его личную доску.")
    return board


FIND = r"""
const matches = f=>{
  if(f.type!=="frame" || f.parent?.type!=="board") return false;
  if(p.ids.includes(f.id)) return true;
  const m=f.label.match(/^\s*№?\s*(\d+)(?:\s*[-–—]\s*(\d+))?(?!\d)/);
  return (m && +m[1]<=p.number && p.number<=+(m[2]||m[1])) ||
    f.children.some(c=>c.type==="image" && Number(c.name.split(".")[0])===p.number && /^\d+\.\d+\.\d+/.test(c.name));
};
const selected = p.selected ? holst.getNodeById(p.selected) : null;
const frames = p.selected ? (selected && matches(selected) ? [selected] : []) : holst.board.findAll(matches);
return {frames:frames.map(f=>({id:f.id,label:f.label}))};
"""

FIND_KEGE = """
const wanted = new Set(p.map(key=>key+".png"));
const frames = new Map();
for (const node of holst.board.findAll(n=>n.type==="image" && wanted.has(n.name))) {
    let root = node;
    while (root.parent && root.parent.type!=="board") root = root.parent;
    if (root.type!=="frame" || !wanted.delete(node.name))
        return {problem:"Проверьте привязку карточки "+node.name+" к фрейму КЕГЭ."};
    frames.set(root.id, {id:root.id,label:root.label});
}
if (wanted.size) return {problem:"Некоторые карточки КЕГЭ не найдены на исходной доске."};
return {frames:[...frames.values()]};
"""


EXISTING = """
const byLabel=new Map();
for(const node of holst.board.children) {
  if(node.type==="frame" && !byLabel.has(node.label)) byLabel.set(node.label,node);
}
const copies={};
for(const frame of p){
  const known=frame.copyId ? holst.getNodeById(frame.copyId) : null;
  const node=known?.type==="frame" ? known : byLabel.get(frame.label);
  if(node) copies[frame.id]=node.id;
}
return {copies};
"""


def invoke(client, script, data, description):
    return client.run("const p="+json.dumps(data)+";\n"+script, description)


def find_copies(client, frames, known, report):
    query = [dict(id=f["id"], label=f["label"], copyId=known.get(f["id"])) for f in frames]
    copies = invoke(client, EXISTING, query, "Проверить существующие фреймы")["copies"]
    for frame in frames:
        frame_id = frame["id"]
        copy_id = copies.get(frame_id)
        remembered = copy_id or known.get(frame_id)
        if remembered:
            report(frame_id, remembered, bool(copy_id))
    return copies


def check_copies(target, frames, known, report):
    with closing(holst.Desktop()) as client:
        client.connect(target, start_app=False)
        find_copies(client, frames, known, report)


def copy_frames(src, target, frames, progress, known, report):
    with holst_clipboard.macro(), closing(holst.Desktop()) as dst:
        dst.connect(target, start_app=False)
        copies = find_copies(dst, frames, known, report)
        pending = [frame for frame in frames if frame["id"] not in copies]
        for index, frame in enumerate(pending, 1):
            prefix = f"Фрейм {index} из {len(pending)}"
            progress(f"{prefix} · {frame['label']}")
            copy_id = holst_clipboard.copy_frame(src, dst, frame, prefix, progress)
            report(frame["id"], copy_id, True)
        return len(pending)


def copy_kege(number, target, keys, progress, known, report):
    board = catalogue.boards().get(number, ("", ""))[0]
    if not board or not target or is_catalogue(target) or not keys:
        raise ValueError("Проверьте подборку КЕГЭ и доску ученика.")
    with closing(holst.Desktop()) as src:
        src.connect(board, start_app=False)
        frames = invoke(src, FIND_KEGE, sorted(keys), "Найти внешние фреймы КЕГЭ")["frames"]
        added = copy_frames(src, target, frames, progress, known, report)
    return f"Добавлено фреймов: {added}. Уже на доске: {len(frames)-added}."


def copy_topic(source, target, number, progress, selected=None, *, known=None, report=None):
    if not source or source != source_for(number) or not target or is_catalogue(target):
        raise ValueError("Проверьте номер задания и доску ученика.")
    with closing(holst.Desktop()) as src:
        src.connect(source, start_app=False)
        in_index = catalogue.FRAME_INDEX.get(number, [])
        ids = [frame["id"] for frame in in_index]
        query = {"number": int(number.split(".")[0]), "selected": selected, "ids": ids}
        frames = invoke(src, FIND, query, "Найти фреймы по номеру")["frames"]
        if not frames:
            if selected:
                raise RuntimeError("Выбранный фрейм больше не найден на исходной доске.")
            return "Для этого номера на исходной доске нет фреймов."
        added = copy_frames(src, target, frames, progress, known or {}, report or (lambda *_: None))
    if selected:
        return ("Добавлен на доску · " if added else "Уже на доске · ") + frames[0]["label"]
    return f"Добавлено фреймов: {added}. Уже на доске: {len(frames)-added}."
