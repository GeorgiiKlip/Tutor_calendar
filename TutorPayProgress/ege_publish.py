"""Holst publication for TutorPay Progress, grouped by block, number and subtype."""
import html
import json
import mimetypes
import tempfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from uuid import UUID

from PIL import Image
import ege_bank as bank
import ege_holst
import ege_topics
import ege_answers
from tutor_calendar.holst import Desktop


def boards(root):
    mapping = {}
    for block in json.loads((root/'progress-boards.json').read_bytes()):
        for n in block['nums']:
            if n in mapping:
                raise ValueError(f'Два блока для №{n}')
            mapping[n] = (str(UUID(block['id'])), block['name'])
    if set(mapping) != set(range(1, 28)):
        raise ValueError('Неполная карта досок')
    return mapping


def files_for(row, root, temp):
    key = row['id']
    folder = root/key
    files = {'card':folder/row['card_path']}
    for i, name in enumerate(json.loads(row['attachments'])):
        if Path(name).name != name or not name.startswith(key):
            raise ValueError(f'Проверьте имя файла {key}')
        files[f'file{i}'] = folder/name
    solution = folder/'progress-solution.txt'
    if solution.exists():
        title, method, answer, body = solution.read_text('utf8').split('\n', 3)
        suffix = '\n\nИсточник: '+row['content_hash']+'\n'
        steps = body.removesuffix(suffix).strip()
        if (not body.endswith(suffix) or not steps or title != f"№{row['exam_number']} · {key}"
                or answer != 'Ответ: '+ege_answers.reference(row)
                or (method == 'Локальный расчёт' and ege_answers.local(row) != (ege_answers.reference(row), steps))):
            raise ValueError(f'{key}: проверьте решение перед отправкой')
        files['solution'] = temp/(key+'_solution.txt')
        files['solution'].write_text(f'{title}\n{method}\n{answer}\n\n{steps}\n', 'utf8')
    elif row['solution_verified'] and row['ai_solution_path'] == key+'_solution.txt':
        files['solution'] = folder/row['ai_solution_path']
    for path in files.values():
        if not 0 < path.stat().st_size <= 50*1024**2:
            raise ValueError(f'Размер {path.name} вне ограничений Holst')
        ege_holst.MIME.setdefault(path.suffix, mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
    return files


PLACE = """
const all = holst.board.findAll();
const frames = all.filter(n=>n.type==="frame");
const duplicates = all.filter(n=>n.type==="image" && n.name===p.key+".png");
if(duplicates.length>1) throw Error("Несколько карточек "+p.key);
const roots = holst.board.children;
let group = roots.find(n=>n.type==="frame" && n.label===p.label);
if(duplicates.length){
    const inner=duplicates[0].parent;
    if(inner.type!=="frame" || inner.parent.type!=="frame") throw Error("Карточка вне группы "+p.key);
    const ids={...p.saved,card:duplicates[0].id};
    for(const f of p.files) {
        let node=inner.children.find(n=>n.type==="file" && n.name===f.name);
        if(!node && f.asset && !p.saved[f.role]){
            const y=inner.children.filter(n=>n.x>900).reduce((y,n)=>Math.max(y,n.y+n.height+72),160);
            if(y+140>inner.height) throw Error("Нет места для файла "+f.name);
            node=holst.createFile({assetId:f.asset,name:f.name,width:64});
            inner.appendChild(node);
            node.update({x:1040,y});
        }
        if(!node) throw Error("Проверьте файл на доске "+f.name);
        ids[f.role]=node.id;
    }
    return {existing:true,ids,outer:inner.parent.id,inner:inner.id,label:inner.parent.label,resultLink:holst.getResultLink()};
}
if(frames.some(n=>n.label.endsWith(" · "+p.key))) throw Error("На доске неполная карточка "+p.key);
if(!group){
    const x=roots.reduce((end,n)=>Math.max(end,n.absoluteBounds.x+n.absoluteBounds.width+160),0);
    group=holst.createFrame({label:p.label,x,y:0,width:1400,height:p.height+155,fill:"#E4EEF3"});
}
const top=group.children.reduce((y,n)=>Math.max(y,n.y+n.height+84),84);
const height=top+p.height+64;
if(group.width<1390) throw Error("Слишком узкий фрейм "+p.label);
if(group.height<height){
    const b=group.absoluteBounds;
    for(const other of roots){
        const o=other.absoluteBounds;
        if(other.id!==group.id && o.x<b.x+b.width && o.x+o.width>b.x &&
           o.y<b.y+height && o.y+o.height>b.y+b.height) throw Error("Освободите место под "+p.label);
    }
    group.update({height});
}
const inner=holst.createFrame({label:p.title,width:1280,height:p.height,fill:"#FFFFFF"});
group.appendChild(inner);
inner.update({x:60,y:top});
const ids={};
function put(role,n,x,y){
    inner.appendChild(n);
    n.update({x,y});
    ids[role]=n.id;
    if(n.x+n.width>inner.width+1 || n.y+n.height>inner.height+1) throw Error("Выход за край: "+role);
    return n;
}
const meta=put("meta",holst.createText({html:p.meta,fontSize:21,textColor:"#156651",width:1190}),36,24);
const y=Math.max(90,meta.y+meta.height+20);
put("card",holst.createImage({assetId:p.card,name:p.key+".png",width:860}),36,y);
const answer=put("answer",holst.createText({html:p.answer,fontSize:24,textColor:"#164D44",width:298}),936,y);
let fy=answer.y+answer.height+38;
for(const f of p.files){
    const node=put(f.role,holst.createFile({assetId:f.asset,name:f.name,width:64}),1040,fy);
    fy+=Math.max(145,node.height+68);
}
return {ids,outer:group.id,inner:inner.id,label:group.label,resultLink:holst.getResultLink()};
"""


def publish_one(client, db, row, topic, files, known):
    key = row['id']
    board = client.board
    n = row['exam_number']
    ordinal = bank.board_number(db, board, key)
    level = row['difficulty']
    difficulty = bank.LEVEL[level] if isinstance(level,int) and 0 <= level < len(bank.LEVEL) else ''
    meta = ' · '.join(filter(None, [f'{ordinal}   №{n}', key, row['origin'], str(row['year']), difficulty]))
    def tag(s):
        return '<p>'+html.escape(s)+'</p>'
    with Image.open(files['card']) as image:
        h = round(860*image.height/image.width)
    uploaded = {}
    saved = json.loads(row['holst_object_ids'] or '{}')
    if files['card'].name not in known or not set(files).issubset(saved):
        items = [(k,f) for k,f in files.items() if f.name not in known]
        for i in range(0,len(items),10):
            uploaded.update(ege_holst.assets(client, dict(items[i:i+10])))
    parts = [dict(role=k,name=f.name,asset=uploaded.get(k)) for k,f in files.items() if k!='card']
    spec = dict(key=key, title=f'{ordinal} · {key}', label=f'№{n} · {topic}',
                meta=tag(meta), answer=tag('Ответ: '+(ege_answers.reference(row) or 'нет ключа')),
                saved=saved, height=max(h+170, 265+145*(len(parts)+int('solution' not in files))+40*(len(row['answer'])//18)),
                card=uploaded.get('card'),files=parts)
    result = client.run('const p='+json.dumps(spec,ensure_ascii=False)+';'+PLACE, 'КЕГЭ · '+key)
    if not result.get('existing') and set(result['ids']) != {*files, 'meta','answer'}:
        raise RuntimeError(f'{key}: неполный комплект на доске')
    with db:
        db.execute('UPDATE tasks SET holst_board_id=?,holst_object_ids=?,subtype=?,block=? WHERE id=?',
                   (board,json.dumps(result['ids']),result['label'].removeprefix(f'№{n} · '),boards(bank.ROOT)[n][1],key))
        db.execute('INSERT OR REPLACE INTO progress_frames VALUES(?,?,?,?,?)',
                   (board,key,result['outer'],result['inner'],result['label']))
    print(key, '· уже на доске' if result.get('existing') else '· добавлено',result['label'],flush=True)
    return result


def sync(db, root):
    rows, topics = ege_topics.plan(db, root)
    mapping = boards(root)
    db.execute('''CREATE TABLE IF NOT EXISTS progress_frames(
        board TEXT, task TEXT, outer_id TEXT, inner_id TEXT, label TEXT, PRIMARY KEY(board,task))''')
    groups = defaultdict(list)
    with tempfile.TemporaryDirectory() as tmp:
        for row in rows:
            board, name = mapping[row['exam_number']]
            if row['holst_board_id'] not in (None, board):
                raise ValueError(f"{row['id']} уже связано с другой доской")
            groups[board,name].append((row, files_for(row, root, Path(tmp))))
        for (board, name), items in groups.items():
            print(name, flush=True)
            with closing(Desktop()) as client:
                client.connect(board)
                known = set(client.run('return {names:holst.board.findAll(n=>n.type==="image"||n.type==="file").map(n=>n.name)}',
                                       'Поиск ранее размещённых карточек')['names'])
                items.sort(key=lambda pair:(pair[0]['exam_number'],topics[pair[0]['id']],
                                            pair[0]['difficulty'] or 0,pair[0]['id']))
                for row, files in items:
                    if row['holst_board_id'] and all(p.name in known for p in files.values()) and row['holst_object_ids']:
                        print(row['id'], '· уже на доске',flush=True)
                        continue
                    publish_one(client,db,row,topics[row['id']],files,known)
                expected = {row['card_path']:[p.name for k,p in files.items() if k!='card'] for row,files in items}
                report = client.run('const expected='+json.dumps(expected)+''';
                    const images=holst.board.findAll(n=>n.type==="image");
                    const bad=Object.keys(expected).filter(name=>{
                        const found=images.filter(n=>n.name===name);
                        if(found.length!==1) return true;
                        const f=found[0].parent;
                        if(f.type!=="frame" || f.parent.type!=="frame") return true;
                        return !f.children.some(n=>n.type==="text" && n.richText.includes("Ответ")) ||
                            expected[name].some(file=>f.children.filter(n=>n.type==="file" && n.name===file).length!==1);
                    });
                    return {bad,resultLink:holst.getResultLink()};''','Проверка размещения КЕГЭ')
                if report['bad']:
                    raise RuntimeError('Проверьте карточки: '+', '.join(report['bad']))
                with db:
                    db.executemany('UPDATE tasks SET block=? WHERE id=?', [(name,row['id']) for row,_ in items])
                print('На доске:',len(items),report['resultLink'],flush=True)

