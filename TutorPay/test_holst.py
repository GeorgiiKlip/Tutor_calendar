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
