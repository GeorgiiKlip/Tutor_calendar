import json
import subprocess
import unittest
from unittest.mock import MagicMock, call, patch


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
        const board = {type:"board"};
        const roots = [
          {type:"frame",parent:board,label:"7. 06",id:"a",children:[]},
          {type:"frame",parent:board,label:"17. 01",id:"b",children:[]},
          {type:"frame",parent:board,label:"№19-21",id:"c",children:[]}
        ];
        const cards = [
          {type:"image",name:"KEGE-1.png",parent:{type:"frame",parent:roots[0]}},
          {type:"image",name:"KEGE-2.png",parent:{type:"frame",parent:roots[0]}}
        ];
        board.children = roots;
        board.findAll = fn => [...roots,...cards].filter(fn);
        const holst={board,getNodeById:id=>roots.find(f=>f.id===id)};
        const find=p=>{""" + fc.FIND + """};
        const kege=p=>{""" + fc.FIND_KEGE + """};
        const existing=p=>{""" + fc.EXISTING + """};
        const ids=(number,selected)=>find({number,selected,ids:[]}).frames.map(f=>f.id);
        const found=kege(["KEGE-1","KEGE-2"]).frames.map(f=>f.id);
        const byLabel=existing([{id:"source",label:roots[0].label}]).copies;
        roots[0].label="renamed";
        const byId=existing([{id:"source",label:"old",copyId:"a"}]).copies;
        console.log(JSON.stringify([ids(20),ids(17,"b"),ids(7,"b"),found,byLabel,byId]));
        """
        result = subprocess.check_output(["node", "-"], input=script.encode())
        self.assertEqual(json.loads(result), [["c"], ["b"], [], ["a"], {"source":"a"}, {"source":"a"}])

    def test_frame_coverage(self):
        for number, tasks in catalogue.by_topic([]).items():
            groups = catalogue.frames(number, tasks)
            self.assertTrue(all(g["id"] for g in groups))
            self.assertCountEqual([t["n"] for g in groups for t in g["items"]],
                                  [t["n"] for t in tasks])

    def test_one_frame(self):
        frames = catalogue.frames("7", [])
        selected = frames[1]["id"]
        def invoke(client, script, data, description):
            if script == fc.FIND:
                self.assertEqual(data["selected"], selected)
                self.assertEqual(data["number"], 7)
                return dict(frames=[frames[1]])
            self.assertEqual(script, fc.EXISTING)
            return dict(copies={})

        with (patch.object(fc.holst, "Desktop") as desktop,
              patch.object(fc, "invoke", side_effect=invoke),
              patch.object(fc.holst_clipboard, "copy_frame", return_value="copy") as macro):
            result = fc.copy_topic(fc.source_for("7"), "test", "7", MagicMock(), selected)
            self.assertIn(frames[1]["label"], result)
            self.assertEqual(macro.call_args.args[2], frames[1])
            self.assertEqual(desktop.return_value.connect.call_args_list, [
                call(fc.source_for("7"), start_app=False), call("test", start_app=False),
            ])

    def test_refresh_recreates_a_removed_copy(self):
        frame = catalogue.frames("7", [])[0]
        frame_id = frame["id"]
        report = MagicMock()
        with (patch.object(fc.holst, "Desktop"), patch.object(fc, "invoke") as invoke,
              patch.object(fc.holst_clipboard, "copy_frame", return_value="new") as macro):
            invoke.side_effect = [{"frames": [frame]}, {"copies": {frame_id: "old"}}]
            fc.copy_topic(fc.source_for("7"), "test", "7", MagicMock(), frame_id,
                          known={frame_id: "old"}, report=report)
            macro.assert_not_called()
            report.assert_called_once_with(frame_id, "old", True)

            report.reset_mock()
            invoke.side_effect = [{"frames": [frame]}, {"copies": {}}]
            fc.copy_topic(fc.source_for("7"), "test", "7", MagicMock(), frame_id,
                          known={frame_id: "old"}, report=report)
            macro.assert_called_once()
            self.assertEqual(report.call_args_list, [call(frame_id, "old", False), call(frame_id, "new", True)])
