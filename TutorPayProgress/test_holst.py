import json
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from tutor_calendar import holst


class FakeDesktop:
    """Run the actual Holst JS against in-memory frame objects."""
    roots = []
    shots = []
    fail = False

    def close(self):
        pass

    def connect(self, board):
        pass

    def run(self, code, description):
        js = """
        const roots = """ + json.dumps(self.roots) + """;
        const attach = frame => {
            frame.appendChild = dot => frame.children.push(dot);
            frame.findAll = fn => frame.children.filter(fn);
        };
        roots.forEach(attach);
        const holst = {board:{children:roots}, getNodeById:id=>roots.find(f=>f.id===id),
            createShape(props){return {...props,type:"shape",update(coords){Object.assign(this,coords)}};},
            getResultLink:()=>"", createFrame(props){
                const node={...props,absoluteBounds:props,type:"frame",id:String(roots.length),children:[]};
                attach(node); roots.push(node); return node;
            }};
        const result=(()=>{""" + code + """})();
        console.log(JSON.stringify({roots,result}));
        """
        data = json.loads(subprocess.check_output(["node", "-"], input=js.encode()))
        self.roots[:] = data["roots"]
        if self.fail:
            raise TimeoutError
        if "problem" in data["result"]:
            raise RuntimeError(data["result"]["problem"])
        return data["result"]

    def image(self, frame):
        self.shots.append(frame)
        return frame.encode()


@unittest.skipUnless(shutil.which("node"), "Requires Node for the mock Holst runtime")
class HolstTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(holst, "DATABASE", Path(temp.name) / "lessons.db"))
        self.enterContext(patch.object(holst, "Desktop", FakeDesktop))
        FakeDesktop.roots = [dict(type="frame", id="bank", label="Банк",
                                  absoluteBounds=dict(x=-500, y=100, width=4500, height=8000))]
        FakeDesktop.shots = []
        FakeDesktop.fail = False

    def launch(self, key="a"):
        holst.process("board", key, "12.12.2026 18:00")

    def test_repeat_and_same_day(self):
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(self.launch, ["a", "a"]))
        self.launch("b")
        self.launch()
        bank, lesson, hw, second, second_hw = FakeDesktop.roots
        self.assertGreater(lesson["y"], 8100)
        self.assertIn("12.12.2026", hw["label"])
        self.assertEqual(hw["x"], lesson["x"])
        self.assertGreater(hw["y"], lesson["y"] + lesson["height"])
        self.assertGreater(second["x"], lesson["x"] + lesson["width"])
        self.assertEqual(second_hw["y"], hw["y"])

    def test_markers(self):
        self.launch()
        self.launch()
        for frame in FakeDesktop.roots[1:]:
            dots = frame["children"]
            for dot in dots:
                self.assertAlmostEqual(dot["width"], 112 / 3)
                self.assertAlmostEqual(dot["height"], 112 / 3)
            self.assertEqual([d["fill"] for d in dots], ["#E53935", "#FB8C00", "#20B15A"])
            self.assertEqual([(d["x"], d["y"]) for d in dots], [(72,72), (228,72), (384,72)])
        dots.pop()
        dots.append(dict(dots[0], y=900))
        self.launch()
        self.assertEqual(len(FakeDesktop.roots[2]["children"]), 4)

    def test_manual_resize(self):
        self.launch()
        _, lesson, hw = FakeDesktop.roots
        self.assertEqual((lesson["width"], hw["width"]), (4000/3, 4000/3))
        self.assertEqual((lesson["height"], hw["height"]), (6500/3, 4000/3))
        self.assertAlmostEqual(hw["y"] - lesson["y"], 6500/3 + 700)
        hw["width"] = hw["absoluteBounds"]["width"] = 6100
        hw["children"] = [1]
        self.launch()
        self.launch("b")
        _, lesson, hw, second, _ = FakeDesktop.roots
        self.assertEqual(hw["width"], 6100)
        self.assertEqual(second["x"], hw["x"] + 6100 + 1200)
        with patch.object(holst, "describe", return_value="ДЗ"):
            holst.process("board", "a", "date", True)
        self.assertEqual(FakeDesktop.shots, [hw["id"]])

    def test_configured_sizes_apply_to_new_pairs(self):
        self.launch()
        sizes = dict(lessonWidth=900.5, lessonHeight=1600, homeworkWidth=2200, homeworkHeight=1350)
        holst.process("board", "a", "date", frame_sizes=sizes)
        holst.process("board", "b", "date", frame_sizes=sizes)
        holst.process("board", "c", "date", frame_sizes={"lessonHeight": 1800})
        _, initial, _, lesson, homework, following, following_homework = FakeDesktop.roots
        self.assertAlmostEqual(initial["width"], 4000 / 3)
        self.assertEqual((lesson["width"], lesson["height"]), (900.5, 1600))
        self.assertEqual((homework["width"], homework["height"]), (2200, 1350))
        self.assertEqual(homework["x"], lesson["x"])
        self.assertEqual(homework["y"], lesson["y"] + lesson["height"] + 700)
        self.assertGreater(following["x"], homework["x"] + homework["width"])
        self.assertEqual((following["width"], following["height"]), (4000 / 3, 1800))
        self.assertEqual(following_homework["height"], 4000 / 3)

    def test_lost_response(self):
        FakeDesktop.fail = True
        with self.assertRaises(TimeoutError):
            self.launch()
        FakeDesktop.fail = False
        self.launch()
        self.assertEqual(len(FakeDesktop.roots), 3)

    def test_copied_image_index(self):
        self.launch()
        frame = FakeDesktop.roots[1]
        name = "07.06.13 · Кодирование изображений · 6108.png"
        frame["children"].append(dict(type="image", name=name, absoluteBounds={
            "x": frame["x"] + 400, "y": frame["y"] + 1300}))
        with patch.object(holst, "describe", return_value="Сводка") as describe:
            holst.process("board", "a", "date", True)
            self.assertEqual(describe.call_args.args[2], {"Урок": [[name, 30, 60]]})

    def test_summary_is_scoped(self):
        self.launch()
        self.launch("another")
        with self.assertRaisesRegex(RuntimeError, "пусты"):
            holst.process("board", "a", "date", True)
        for node in FakeDesktop.roots[1:]:
            node["children"] = [1]
        with patch.object(holst, "describe", return_value="Сводка") as describe:
            holst.process("board", "a", "date", True)
            describe.assert_called_once_with({"Урок": b"1", "ДЗ": b"2"}, "date", {})
            self.assertEqual(FakeDesktop.shots, ["1", "2"])
        self.assertEqual(holst.cached("board", "a"), "Сводка")
        self.assertEqual(holst.cached("board", "another"), "")
        self.assertEqual(holst.cached("other", "a"), "")
        FakeDesktop.roots.pop(1)
        with self.assertRaisesRegex(RuntimeError, "удалён"):
            self.launch()

    def test_completion_markers_cover_copies_without_duplicates(self):
        script = """
        const nodes=[];
        const board={type:"board",findAll:fn=>nodes.filter(fn)};
        function put(node,parent) {
            node.parent=parent;
            Object.defineProperty(node,"absoluteBounds",{get(){
                const frame=this.parent.type==="frame" ? this.parent : null;
                return {x:this.x+(frame?.x || 0),y:this.y+(frame?.y || 0),width:this.width,height:this.height};
            }});
            node.update=function(props){Object.assign(this,props)};
            nodes.push(node);
            return node;
        }
        function appendChild(node,options) {
            if(!options.preserveAbsolute) throw Error("Missing position preservation");
            const bounds=node.absoluteBounds;
            node.parent=this;
            node.x=bounds.x-(this.x || 0); node.y=bounds.y-(this.y || 0);
        }
        board.appendChild=appendChild;
        const frame=put({type:"frame",id:"frame",x:200,y:300,appendChild},board);
        const hw=put({type:"frame",id:"hw",x:500,y:900,appendChild},board);
        const image=(id,name,x,parent)=>put({type:"image",id,name,x,y:40,width:220,height:200},parent);
        const first=image("a","07.06.13 · Задача.png",80,frame);
        image("b","7.6.13 · Та же задача.png",10,hw);
        image("c","KEGE-123-20.png",80,hw);
        image("d","KEGE-123.png",80,hw);
        image("outside","07.06.13 · Задача без фрейма.png",80,board);
        image("pending","07.06.14 · Условие.png",80,frame);
        const holst={board,getResultLink:(id="")=>"https://example.test/"+id,
          createShape:props=>put({type:"shape",text:"✓",...props},board)};
        const mark=p=>{""" + holst.MARK_COMPLETED + """};
        const indices=["07.06.13","KEGE-123-20"];
        const firstPass=mark(indices).added;
        first.x+=50;
        const secondPass=mark(indices).added;
        const badges=nodes.filter(n=>n.type==="shape").map(n=>[n.link.split("/").at(-1),n.absoluteBounds.x,n.parent.id]);
        console.log(JSON.stringify({firstPass,secondPass,badges}));
        """
        data = json.loads(subprocess.check_output(["node", "-"], input=script.encode()))
        self.assertEqual(data, dict(firstPass=3, secondPass=0,
                                    badges=[["a", 288, "frame"], ["b", 468, None], ["c", 538, "hw"]]))
