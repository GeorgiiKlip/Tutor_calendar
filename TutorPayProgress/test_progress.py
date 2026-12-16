import sqlite3
import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtCore import QObject, QCoreApplication
from openpyxl import Workbook

from tutor_calendar import progress
from tutor_calendar.planning import parse, recommend, formatted, extract, read_plan

PLAN = "Раздел: Алгебра\nТема: Корни\n12 | Знаки\n17 | Подбор\n18 | Проверка\nТема: Графики\n19 | Нули"


class PlanningTests(unittest.TestCase):
    def test_roundtrip(self):
        tasks = parse(PLAN)
        self.assertEqual(tasks, parse(formatted(tasks)))
        self.assertEqual(tasks["17"]["topic"], "Алгебра / Корни")

    def test_table(self):
        plan = parse("Раздел | Тема | Номер | Название | Условие\nАлгебра | Корни | 17 | Подбор | Вычислите\n | | 18 | Проверка |")
        self.assertEqual(plan["18"]["topic"], "Алгебра / Корни")
        self.assertEqual(plan["17"]["condition"], "Вычислите")

    def test_instruction(self):
        result = recommend(parse(PLAN), [], "Начать с задания № 17, затем вернуться к № 12. Пока не переходить к новой теме.", "19")
        self.assertEqual(result["sequence"], ["17","12"])
        self.assertNotIn("19", result["extra"])

    def test_attempts(self):
        h = [dict(n="12",grade=3)]
        self.assertIn("12",recommend(parse(PLAN),h)["review"])
        h.append(dict(n="12",grade=1))
        result = recommend(parse(PLAN),h,skip=["17"])
        self.assertEqual(result["primary"],"18")
        self.assertNotIn("12",result["review"])

    def test_summary(self):
        self.assertEqual(list(extract("№ 12 — легко\n№ 17 — сложно\nДомашнее задание\n№ 18 — легко")), [("12",1),("17",3)])

    def test_files(self):
        with tempfile.TemporaryDirectory() as d:
            x = Path(d)/"plan.xlsx"
            w = Workbook()
            w.active.append([12,"Знаки","Корни"])
            w.save(x)
            self.assertEqual(parse(read_plan(x))["12"]["title"],"Знаки")
            doc = Path(d)/"plan.docx"
            with ZipFile(doc,"w") as z:
                z.writestr("word/document.xml",'<document xmlns="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><body><p><t>№ 17 Подбор</t></p></body></document>')
            self.assertEqual(parse(read_plan(doc))["17"]["title"],"Подбор")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.app = QCoreApplication.instance() or QCoreApplication([])
        self.cal = QObject()
        self.cal.schedule = {}
        self.cal.lesson_notes = {}
        self.enterContext(patch.object(progress.holst,"DATABASE",Path("missing.test.db")))
        self.p = progress.Progress(self.cal,":memory:")
        self.addCleanup(self.p.db.close)
        self.p.open("A")
        self.assertTrue(self.p.act("plan",dict(name="Алгебра",body=PLAN)))

    def test_shared(self):
        p = self.p
        self.assertTrue(p.act("add",dict(n="12",stamp="2026-01-01 11:00",grade=1,title="",topic="")))
        self.assertEqual(p.state["rec"]["primary"],"17")
        p.open("B")
        p.act("assign",dict(name="Алгебра"))
        self.assertEqual(p.state["rec"]["primary"],"12")
        p.act("plan",dict(name="Алгебра",body="12\n18"))
        p.open("A")
        self.assertEqual(p.state["rec"]["primary"],"18")
        row = p.state["history"][0]
        p.act("grade",dict(id=row["id"],grade=3))
        self.assertIn("12",p.state["rec"]["review"])
        p.act("grade",dict(id=row["id"],grade=-1))
        self.assertEqual(p.state["rec"]["primary"],"12")

    def test_cache(self):
        p = self.p
        class Pool:
            calls = 0
            def submit(self,fn,data):
                self.calls+=1
                self.future=Future()
                return self.future
        pool = self.cal._holst_pool = Pool()
        p.act("ai",dict(enabled=True))
        pool.future.set_result((["Объяснить"]*2,"Проверить знаки"))
        p.open("A")
        self.assertEqual(pool.calls,1)
        self.assertEqual(p.state["rec"]["mode"],"Codex")
        p.act("position",dict(n="17"))
        self.assertEqual(pool.calls,2)

    def test_frame_copy_state_persists_per_board(self):
        board_a = "11111111-2222-4333-8444-555555555555"
        board_b = "11111111-2222-4333-8444-555555555556"
        self.cal.resources = {"a": (f"https://app.holst.so/board/{board_a}", ""),
                              "b": (f"https://app.holst.so/board/{board_b}", "")}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "progress.sqlite3"
            db = sqlite3.connect(path)
            with db:
                db.execute("""CREATE TABLE frame_copies (
                    board TEXT, source_id TEXT, copy_id TEXT NOT NULL, present INTEGER NOT NULL,
                    PRIMARY KEY(board, source_id))""")
                db.execute("INSERT INTO frame_copies VALUES (?,?,?,?)", (board_a, "original", "copy", 1))
            db.close()
            p = progress.Progress(self.cal, path)
            p.open("A")
            self.assertEqual(p.frameCopies(), {"original": {"present": True, "refreshed": False}})
            p.record_frame_copy(board_a, "original", "copy", True, True)
            p.record_frame_copy(board_a, "original", "copy", True)
            p.db.close()

            p = progress.Progress(self.cal, path)
            try:
                p.open("A")
                self.assertEqual(p.frameCopies(), {"original": {"present": True, "refreshed": True}})
                p.record_frame_copy(board_a, "original", "copy", False)
                self.assertEqual(p.frameCopies(), {"original": {"present": False, "refreshed": False}})
                p.open("B")
                self.assertEqual(p.frameCopies(), {})
            finally:
                p.db.close()

    def test_completed_indices_use_only_the_students_recorded_attempts(self):
        p = self.p
        stamp = "2026-01-01 11:00"
        with tempfile.TemporaryDirectory() as temp, patch.object(progress.holst, "DATABASE", Path(temp) / "holst.db"):
            db = progress.holst.connect_db()
            with db:
                db.execute("INSERT INTO pairs(board,event,token,stamp,summary) VALUES(?,?,?,?,?)", (
                    "board", "lesson", "token", stamp,
                    "Решили 7.6.13.\nKEGE-42-20 — не решили.\nДомашнее задание\nРешить 07.06.14."))
            db.close()
            with p.db:
                p.db.execute("INSERT INTO events VALUES(?,?,?,?)", ("lesson", "A", stamp, "Проведено"))
            self.assertTrue(p.act("add", dict(n="KEGE-51-21", stamp=stamp, grade=0, title="", topic="")))
            self.assertEqual(p.completed_indices("A"), {"07.06.13", "KEGE-51-21"})
            self.assertEqual(p.completed_indices("B"), set())
            self.assertTrue(p.act("grade", dict(id="lesson:7.6.13:0", grade=-1)))
            self.assertEqual(p.completed_indices("A"), {"KEGE-51-21"})

