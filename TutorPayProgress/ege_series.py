"""Resumable bank imports. Do not disturb the selection in the interactive window."""
import sys
import json
import re
from contextlib import closing
from functools import lru_cache

import ege_import as e
import ege_publish as pub
import ege_topics as topics

ROOT = e.bank.ROOT
RUN = ROOT/'series'
RUN.mkdir(exist_ok=True)
BLOCKS = json.loads((ROOT/'progress-boards.json').read_bytes())


def catalog(n):
    path = (ROOT if n in [1,9] else ROOT/'check-catalogs')/f'catalog-{n}.json'
    if not path.exists():
        path.write_bytes(e.download(f'{e.BASE}/api/v1/task/number/{n}'))
    return [t for t in json.loads(path.read_bytes()) if not t.get('hide') and e.task_year(t)>=2025]


def fetch(numbers):
    original = e.download
    @lru_cache(maxsize=60)
    def image(url):
        return original(url)
    e.download=lambda url:image(url) if '/images/' in url else original(url)
    with closing(e.bank.connect()) as db, e.sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge',headless=True)
        page = browser.new_page(device_scale_factor=2,java_script_enabled=False)
        page.route('**/*',lambda route:route.abort())
        for n in numbers:
            failed, keys = [], []
            for t in catalog(19 if n in (20,21) else n):
                part=next(x for x in [t,*(t.get('subTask') or [])] if int(x['number'])==n)
                key=f"KEGE-{t['taskId']}" + (f'-{n}' if part is not t else '')
                existing=db.execute('SELECT * FROM tasks WHERE id=?',(key,)).fetchone()
                try:
                    if not (existing and (ROOT/key/existing['card_path']).exists() and
                            all((ROOT/key/f).exists() for f in json.loads(existing['attachments']))):
                        e.save(db,page,t,part)
                    keys.append(key)
                except Exception as exc:
                    failed.append(key)
                    print(key,str(exc)[:180],flush=True)
            print(n,len(keys),failed,flush=True)
            (RUN/f'{n}.json').write_text(json.dumps(keys),'utf8')
        browser.close()


if __name__=='__main__':
    fetch([int(i) for i in sys.argv[1:]] or [n for i,b in enumerate(BLOCKS,1) if i!=4 for n in b['nums']])



def read_rows(db,n):
    keys=json.loads((RUN/f'{n}.json').read_bytes())
    rows=[db.execute('SELECT * FROM tasks WHERE id=?',(key,)).fetchone() for key in keys]
    if len(keys)!=len(catalog(19 if n in (20,21) else n)) or any(not r or r['exam_number']!=n for r in rows):
        raise ValueError(f'Неполный импорт №{n}')
    return rows


def classify(db,n):
    rows=read_rows(db,n)
    path=RUN/f'topics-{n}.json'
    result=json.loads(path.read_bytes()) if path.exists() else {}
    names=topics.FIXED[n]
    todo=[r for r in rows if r['id'] not in result]
    while todo:
        batch=todo[:36]
        if sum('<img' in r['original_html'] for r in batch)>8:
            batch=batch[:8]
        print('Codex',n,len(todo),flush=True)
        data=topics.ask(batch,ROOT,set(names))
        labels=topics.validate([r['id'] for r in batch],data)
        if not set(labels.values())<=set(names):
            raise ValueError(set(labels.values())-set(names))
        result.update(labels)
        path.write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf8')
        todo=todo[len(batch):]
    return topics.validate([r['id'] for r in rows],result)

