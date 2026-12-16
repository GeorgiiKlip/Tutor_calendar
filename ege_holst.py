"""Publish the verified KEGE pilot through Holst Desktop MCP."""
import hashlib
import html
import struct
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from urllib.parse import urlparse

import requests

from tutor_calendar.holst import Desktop

MIME = {'.png': 'image/png', '.txt': 'text/plain',
        '.ods': 'application/vnd.oasis.opendocument.spreadsheet'}


def upload(pair):
    path, entry = pair
    url = entry['submitUrl']
    if urlparse(url).hostname not in ('127.0.0.1', 'localhost', '::1'):
        raise ValueError('Ожидался локальный адрес Holst Desktop')
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(url, files={'file': (path.name, path.read_bytes(), MIME[path.suffix])},
                                    timeout=70, allow_redirects=False)
            response.raise_for_status()
            obj = response.json()
            return obj.get('data', obj)['assetId']
    except (requests.RequestException, KeyError) as error:
        raise RuntimeError(f'Ошибка загрузки {path.name}: {type(error).__name__}') from None


def assets(client, files):
    if not files:
        return {}
    parts = client.tool('upload_assets', boardId=client.board, count=len(files))
    entries = next(json.loads(p['text'])['data']['uploads'] for p in parts
                   if p.get('text','').startswith('{'))
    with ThreadPoolExecutor(3) as pool:
        return dict(zip(files, pool.map(upload, zip(files.values(), entries)), strict=True))


PLACE = """
const ids={}, added=[];
for(const [role,item] of Object.entries(spec)) {
    let n=item.id && holst.getNodeById(item.id);
    if(!n && item.name) n=holst.board.findAll(o=>o.type===item.type && o.name===item.name)[0];
    if(!n && item.type==="text") n=holst.board.children.find(o=>o.type==="text" &&
        Math.abs(o.x-item.x)<1 && Math.abs(o.y-item.y)<1);
    if(n && role==="card" && item.assetId){
        if(n.type!=="image" || n.name!==item.name) return {problem:"Проверьте привязку PNG"};
        const x=n.x,y=n.y;
        n.update({assetId:item.assetId,width:n.width,height:n.width*ratio,crop:null});
        n.update({x,y});
    }
    if(!n){
        const {id,type,...props}=item;
        if(type==="text") n=holst.createText(props);
        else if(type==="image") n=holst.createImage(props);
        else n=holst.createFile(props);
        added.push(role);
    }
    ids[role]=n.id;
}
return {ids,added,resultLink:holst.getResultLink()};
"""


def publish(client, db, root, row, index, existing):
    key = row['id']
    n = row['exam_number']
    folder = root / key
    files = {'card':folder/(key+'.png'), 'solution':folder/(key+'_solution.txt')}
    if n == 9:
        files['sheet'] = folder/(key+'.ods')
    if not row['solution_verified'] or row['ai_solution_path'] != files['solution'].name:
        raise ValueError(f'{key}: сначала проверьте решение')
    if row['holst_board_id'] not in (None,client.board):
        raise ValueError('Изменилась привязка доски')
    ids = json.loads(row['holst_object_ids'] or '{}')
    missing = {k:p for k,p in files.items() if ids.get(k) not in existing and p.name not in existing}
    png = files['card'].read_bytes()
    width,height = struct.unpack('>II',png[16:24])
    digest = hashlib.sha256(png).hexdigest()
    saved = db.execute('SELECT digest FROM published_cards WHERE board=? AND task=?',
                       (client.board,key)).fetchone()
    if not saved or saved[0]!=digest:
        missing['card']=files['card']
    uploaded = assets(client, missing)
    x, y = -600, -290 + index*(660 if n == 1 else 520)
    title = f"№{n}   ·   {key}   ·   {row['origin']}   ·   {row['year']}"
    meta = f"{title}   ·   Базовый"
    def label(left, top, value, size, color):
        return dict(type='text', x=left, y=top, html='<p><strong>'+html.escape(value)+'</strong></p>',
                    fontSize=size, textColor=color)
    spec = {'meta':label(x,y,meta,22,'#13785D'),
            'topic':label(x,y+36,row['subtype'],25,'#173552'),
            'answer':label(x+900,y+82,'Ответ   '+row['answer'],32,'#155F52')}
    for k,path in files.items():
        spec[k] = dict(type='image' if k=='card' else 'file', name=path.name,
                       x=x if k=='card' else x+1020,
                       y=y+80 if k=='card' else y+(286 if k=='solution' and n==9 else 155),
                       width=860 if k=='card' else 64)
        if k in uploaded:
            spec[k]['assetId']=uploaded[k]
    for k,item in spec.items():
        item['id']=ids.get(k)
    result = client.run(f'const ratio={height/width};const spec='+json.dumps(spec)+';'+PLACE, 'Комплект '+key)
    db.execute('INSERT OR REPLACE INTO published_cards VALUES(?,?,?)',(client.board,key,digest))
    db.execute('UPDATE tasks SET holst_board_id=?,holst_object_ids=? WHERE id=?',
               (client.board,json.dumps(result['ids']),key))
    db.commit()
    print(key, '· добавлено', len(result['added']), flush=True)


def number_cards(db, root, board, rows, number):
    from ege_bank import board_number, render, sync_playwright
    pending = []
    for row in rows:
        key = row['id']
        ordinal = board_number(db, board, key)
        path = root/key/(key+'.png')
        marker = path.with_suffix('.ordinal')
        expected = f'{ordinal}:{hashlib.sha256(path.read_bytes()).hexdigest()}'
        if not marker.exists() or marker.read_text() != expected:
            pending.append((row, ordinal, path, marker))
    if not pending:
        return
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(device_scale_factor=2, java_script_enabled=False)
        page.route('**/*', lambda route: route.abort())
        for row, ordinal, path, marker in pending:
            tmp = path.with_suffix('.new.png')
            if render(page, row['original_html'], tmp, number, ordinal) != row['condition']:
                raise ValueError(f'Изменилось условие {path.name}')
            tmp.replace(path)
            marker.write_text(f'{ordinal}:{hashlib.sha256(path.read_bytes()).hexdigest()}')
        browser.close()


FRAMES = """
const frames=holst.board.findAll(o=>o.type==="frame");
const links={},created=[];
let top=-398;
function frame(id,label,parent,x,y,width,height,fill){
    let node=id && holst.getNodeById(id);
    if(!node) node=frames.find(o=>o.label===label && o.parent.id===parent.id);
    if(node && node.type!=="frame") throw Error("Неверная привязка фрейма");
    if(!node){
        node=holst.createFrame({label,width,height,fill});
        created.push(label);
        if(parent!==holst.board) parent.appendChild(node);
        node.update({x,y});
    }else if(parent!==holst.board && node.parent.id!==parent.id){
        parent.appendChild(node);
        node.update({x,y});
    }
    return node;
}
for(const group of groups){
    const height=120+group.tasks.length*(cardHeight+86);
    const outer=frame(group.id,group.title,holst.board,-692,top,1370,height,"#E4EEF3");
    let y=90;
    for(const task of group.tasks){
        const inner=frame(task.id,task.label,outer,56,y,1258,cardHeight,"#FFFFFF");
        for(const [role,id] of Object.entries(task.ids)){
            const node=holst.getNodeById(id);
            if(!node) throw Error("Не найден объект "+role);
            if(node.parent.id!==inner.id){
                const [x,y]=positions[role];
                inner.appendChild(node);
                node.update({x,y});
            }
        }
        links[task.key]=[outer.id,inner.id];
        y+=cardHeight+86;
    }
    top+=height+140;
}
return {links,created,resultLink:holst.getResultLink()};
"""


def arrange(client, db, number, rows):
    db.execute("""CREATE TABLE IF NOT EXISTS holst_frames(
        board TEXT, task TEXT, topic TEXT, outer_id TEXT, inner_id TEXT,
        PRIMARY KEY(board,task))""")
    groups = {}
    for row in rows:
        key, topic = row['id'], row['subtype']
        ordinal, ids = db.execute("""SELECT ordinal, holst_object_ids FROM tasks
            JOIN board_numbers ON task=id AND board=holst_board_id
            WHERE id=? AND board=?""", (key, client.board)).fetchone()
        saved = db.execute('SELECT * FROM holst_frames WHERE board=? AND task=?',
                           (client.board,key)).fetchone()
        group = groups.setdefault(topic, dict(title=topic, tasks=[], id=None))
        if saved and saved['topic']==topic:
            group['id'] = saved['outer_id']
        group['tasks'].append(dict(key=key, label=f'{ordinal} · {key}', ids=json.loads(ids),
                                   id=saved['inner_id'] if saved else None))
    positions = dict(meta=[36,24], topic=[36,60], card=[36,106], answer=[936,106],
                     sheet=[1056,177], solution=[1056,310 if number==9 else 177])
    config = dict(groups=list(groups.values()), positions=positions,
                  cardHeight=680 if number==1 else 482)
    result = client.run('const {groups,positions,cardHeight}='+json.dumps(config)+';'+FRAMES,
                        'Группировка заданий по типам')
    with db:
        for row in rows:
            db.execute('INSERT OR REPLACE INTO holst_frames VALUES(?,?,?,?,?)',
                       (client.board,row['id'],row['subtype'],*result['links'][row['id']]))
    print('Новых фреймов:', len(result['created']), result['resultLink'], flush=True)


def sync(db, root, limit=5):
    db.execute('CREATE TABLE IF NOT EXISTS published_cards(board TEXT,task TEXT,digest TEXT,PRIMARY KEY(board,task))')
    boards = json.loads((root/'boards.json').read_bytes())
    selection = json.loads((root/'selection.json').read_bytes())
    if set(selection) != set(boards['pilot']) or len(selection) != 10:
        raise ValueError('Выборка отличается от исходного пилота Holst')
    if db.execute("SELECT COUNT(*) FROM tasks WHERE solution_verified=1 AND id IN ("
                  + ",".join("?" for _ in selection) + ")", selection).fetchone()[0] != 10:
        raise ValueError('Сначала проверьте все решения')
    for n in (9,1):
        rows = [r for r in db.execute('SELECT * FROM tasks WHERE exam_number=? ORDER BY subtype,difficulty,id',(n,))
                if r['id'] in selection]
        if len(rows)!=5 or any(r['id']!=f"KEGE-{r['source_id']}" for r in rows):
            raise ValueError('Для пилота нужны пять заданий каждого номера')
        with closing(Desktop()) as client:
            client.connect(boards[str(n)])
            number_cards(db, root, client.board, rows, n)
            state = client.run('return {keys:holst.board.findAll().flatMap(n=>[n.id,n.name||""])}',
                               'Проверка уже размещённых объектов')
            for index,row in enumerate(rows[:limit]):
                publish(client,db,root,row,index,set(state['keys']))
            if limit >= len(rows):
                arrange(client, db, n, rows)
