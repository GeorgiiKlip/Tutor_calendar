"""Copy indexed topic frames through the local Holst Desktop API."""
import json
from pathlib import Path
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from urllib.parse import urlsplit

import requests

from . import holst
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


def destination(student, resources):
    keys = {title_key(student)} | {title_key(k) for k,v in STUDENT_NAMES.items() if v==student}
    boards = {holst.board_id(resources[k][0]) for k in keys if k in resources} - {""}
    if len(boards)!=1:
        raise ValueError("Проверьте привязку доски Holst в карточке занятия ученика.")
    board = boards.pop()
    if board in BOARDS.values():
        raise ValueError("У ученика указана доска каталога. Укажите его личную доску.")
    return board


FIND = r"""
const matches = f=>{
  if(f.type!=="frame") return false;
  const m=f.label.match(/^\s*№?\s*(\d+)(?:\s*[-–—]\s*(\d+))?(?!\d)/);
  return (m && +m[1]<=p && p<=+(m[2]||m[1])) ||
    f.children.some(c=>c.type==="image" && Number(c.name.split(".")[0])===p && /^\d+\.\d+\.\d+/.test(c.name));
};
return {frames:holst.board.findAll(matches).map(f=>({id:f.id,label:f.label}))};
"""

READ = """
const f=holst.getNodeById(p);
if(!f || f.type!=="frame") return {problem:"Фрейм больше не найден."};
function pack(c){
  if(c.type==="group") return {type:"group", children:c.children.map(pack)};
  const props={x:c.x,y:c.y,rotation:c.rotation,link:c.link};
  const item={type:c.type,id:c.id,props};
  const copy=keys=>{for(const k of keys.split(" ")) props[k]=c[k]};
  if(c.type==="image" || c.type==="file"){
    item.url=c.sourceUrl;
    copy("width height name");
    if(c.type==="image") copy("crop borderRadius strokeWidth strokeStyle strokeColor");
  }else if(c.type==="text"){
    copy("width fontSize lineHeight horizontalAlign textColor fill textBackgroundColor");
    props.html=c.richText;
    item.font=c.fontFamily;
  }else if(c.type==="drawing"){
    copy("mode path color strokeWidth scale");
  }else if(c.type==="table"){
    copy("fill strokeColor borderRadius fontSize horizontalAlign verticalAlign");
    props.rows=c.numRows; props.columns=c.numColumns;
    item.widths=Array.from({length:c.numColumns},(_,i)=>c.columnAt(i).width);
    item.heights=Array.from({length:c.numRows},(_,i)=>c.rowAt(i).height);
    item.cells=item.heights.map((_,r)=>item.widths.map((_,j)=>({html:c.cellAt(r,j).richText})));
    item.merges=c.merges;
  }else throw Error("Неизвестный тип объекта: "+c.type);
  return item;
}
return {label:f.label,width:f.width,height:f.height,fill:f.fill,
        backgroundStyle:f.backgroundStyle,items:f.children.map(pack)};
"""

EXISTING = """
return {labels:holst.board.children.filter(n=>n.type==="frame").map(n=>n.label)};
"""

WRITE = """
const roots=holst.board.children;
if(roots.some(n=>n.type==="frame" && n.label===p.label)) return {added:false};
const boxes=roots.map(n=>n.absoluteBounds);
const x=boxes.reduce((v,b)=>Math.max(v,b.x+b.width+600),0);
const y=boxes.reduce((v,b)=>Math.min(v,b.y),0);
const f=holst.createFrame({x,y,label:p.label,width:p.width,height:p.height,
                            fill:p.fill,backgroundStyle:p.backgroundStyle});
async function make(it){
  const a=it.props;
  if(it.type==="group"){
    const members=[];
    for(const child of it.children) members.push(await make(child));
    return holst.group(members);
  }
  if(it.type==="text" && it.font){
    await holst.loadFontAsync(it.font);
    a.fontFamily=it.font;
  }
  const c=it.type==="image"?holst.createImage(a):
          it.type==="file"?holst.createFile(a):
          it.type==="text"?holst.createText(a):
          it.type==="table"?holst.createTable(a):holst.createDrawing(a);
  f.appendChild(c);
  if(it.type==="table"){
    c.setCells(it.cells);
    it.widths.forEach((v,i)=>c.resizeColumn(i,v));
    it.heights.forEach((v,i)=>c.resizeRow(i,v));
    for(const m of it.merges) c.mergeCells(m);
  }
  return c;
}
for(const it of p.items) await make(it);
if(f.children.length!==p.items.length) throw Error("Не все объекты перенесены");
return {added:true,id:f.id,resultLink:holst.getResultLink(f.id)};
"""


def invoke(client, script, data, description):
    return client.run("const p="+json.dumps(data)+";\n"+script,description)


def tool_data(client, name, **kwargs):
    for part in client.tool(name, boardId=client.board, **kwargs):
        if part.get("text","").startswith("{"):
            reply=json.loads(part["text"])
            return reply.get("data",reply)
    raise RuntimeError("Не удалось получить данные Holst.")


def assets(items):
    for item in items:
        if item["type"] in ("file","image"):
            yield item
        yield from assets(item.get("children",[]))


def local(url):
    u=urlsplit(url)
    return u.scheme=="http" and u.hostname in ("127.0.0.1","localhost","::1")


def transfer(pair):
    item, upload = pair
    url = item.pop("url") or ""
    u = urlsplit(url)
    submit = upload["submitUrl"]
    if not local(submit) or not (local(url) or (u.scheme=="https" and (u.hostname or "").endswith(".holst.so"))):
        raise RuntimeError("Не удалось подтвердить адрес файла Holst.")
    with requests.Session() as session:
        session.trust_env=False
        content=session.get(url,timeout=(6,60),allow_redirects=False)
        if content.status_code!=200 or not content.content:
            raise RuntimeError("Holst не отдал исходный файл.")
        response=session.post(submit,files={"file":(item["props"]["name"],content.content,
                              content.headers.get("Content-Type","application/octet-stream"))},
                              timeout=(6,90),allow_redirects=False)
        response.raise_for_status()
        result=response.json()
        item["props"]["assetId"]=result.get("data",result)["assetId"]


def copy_topic(source, target, number, progress):
    if not source or source!=source_for(number) or not target or target in BOARDS.values():
        raise ValueError("Проверьте номер задания и доску ученика.")
    with closing(holst.Desktop()) as src, closing(holst.Desktop()) as dst:
        src.connect(source)
        frames=invoke(src,FIND,int(number.split(".")[0]),"Найти фреймы по номеру")["frames"]
        if not frames:
            return "Для этого номера на исходной доске нет фреймов."
        dst.connect(target)
        labels=set(invoke(dst,EXISTING,None,"Проверить существующие фреймы")["labels"])
        added=0
        for i, frame in enumerate(frames,1):
            if frame["label"] in labels:
                continue
            progress(f"Перенос фрейма {i} из {len(frames)}…")
            payload=invoke(src,READ,frame["id"],"Прочитать содержимое фрейма")
            if payload["label"]!=frame["label"]:
                raise RuntimeError("Исходный фрейм переименован. Повторите перенос.")
            files=list(assets(payload["items"]))
            for start in range(0,len(files),10):
                batch=files[start:start+10]
                uploads=tool_data(dst,"upload_assets",count=len(batch))["uploads"]
                if len(uploads)!=len(batch):
                    raise RuntimeError("Holst не выдал все адреса загрузки.")
                with ThreadPoolExecutor(max_workers=4) as pool:
                    list(pool.map(transfer,zip(batch,uploads)))
            result=invoke(dst,WRITE,payload,"Добавить фрейм с заданиями")
            added+=int(result["added"])
            labels.add(frame["label"])
        return f"Добавлено фреймов: {added}. Уже на доске: {len(frames)-added}."
