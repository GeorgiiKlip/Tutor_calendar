import json
import subprocess
import unittest


from tutor_calendar import catalogue, frame_copy as fc
from tutor_calendar.planning import extract


class TopicTests(unittest.TestCase):
    def test_marks(self):
        history = [dict(n=n, grade=g, stamp="2026-12-12 17:00") for n,g in
                   [("7",1),("7.6.13",3),("07.06.13",1)]]
        topic = catalogue.by_topic(history)["7"]
        self.assertEqual([t["n"] for t in topic if t["done"]], ["07.06.13"])
        item = next(t for t in topic if t["done"])
        self.assertEqual((item["count"],item["grade"]), (2,"Легко"))
        self.assertFalse(any(t["done"] for t in catalogue.by_topic([])["7"]))
        self.assertEqual(list(extract("Разобрали (07.06.13) — легко\nДомашнее задание\n07.06.14 — сложно")), [("07.06.13",1)])

    def test_destination(self):
        with self.assertRaises(ValueError):
            fc.destination("A", {})
        with self.assertRaises(ValueError):
            fc.destination("A", {"a":("https://app.holst.so/board/"+fc.source_for("1"),"")})

    def test_frame_scripts(self):
        script = """
        const roots=[
          {type:"frame",label:"7. 06 Изображения",id:"a",children:[
            {type:"image",name:"07.06.13 · пример",x:40,y:20,width:90,height:30}
          ]},
          {type:"frame",label:"17. 01",id:"b",children:[]},
          {type:"frame",label:"№19-21, Поляков",id:"c",children:[]}
        ];
        const holst={board:{findAll:fn=>roots.filter(fn),children:[]},
          getNodeById:id=>roots.find(r=>r.id===id),
          createFrame:props=>{
            const f={...props,type:"frame",absoluteBounds:props,children:[],appendChild(x){this.children.push(x)}};
            holst.board.children.push(f);return f;
          },createImage:a=>a,getResultLink:()=>"ok"};
        const find=p=>{""" + fc.FIND + """};
        const read=p=>{""" + fc.READ + """};
        const write=async p=>{""" + fc.WRITE + """};
        (async()=>{
          const frame=read("a");
          const first=await write(frame);
          const second=await write(frame);
          console.log(JSON.stringify([find(7).frames.map(f=>f.id),find(20).frames.map(f=>f.id),
            first.added,second.added,holst.board.children[0].children[0].name]));
        })();
        """
        result = subprocess.check_output(["node","-"],input=script.encode())
        self.assertEqual(json.loads(result),[["a"],["c"],True,False,"07.06.13 · пример"])

