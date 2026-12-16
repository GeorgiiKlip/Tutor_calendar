import tempfile, os, json
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timedelta
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from tutor_calendar import assistant as a
from tutor_calendar.week_window import CalendarController

def test_assistant():
    QQuickStyle.setStyle("Material")
    app = QGuiApplication.instance() or QGuiApplication([])
    engine = QQmlApplicationEngine()
    qml = Path(a.__file__).parent / "qml"
    main = QQmlComponent(engine, QUrl.fromLocalFile(str(qml/"Main.qml")))
    assert main.isReady(), main.errorString()
    now = datetime.now(a.MOSCOW)
    cal = QObject()
    cal.pending_statuses = {}
    cal.lesson_notes = {}
    cal.frame_size_overrides = lambda: {"lessonWidth": 1234}
    board = "00000000-0000-0000-0000-000000000001"
    cal.resources = {a.title_key(n): ("https://app.holst.so/board/"+board,"") for n in ("TestA","TestB")}
    cal.schedule = {1:[SimpleNamespace(title=n,key=n,start=now+timedelta(minutes=i),
                                       end=now+timedelta(minutes=i+60),calendar_status="")
                       for n,i in [("TestB",90),("TestA",-15)]]}
    assert next(iter(a.students(cal,now+timedelta(minutes=65))))=="TestB"
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool, \
         patch.object(a,"CHAT",Path(tmp)/"chat.db"), patch.object(a.holst,"DATABASE",Path(tmp)/"holst.db"), \
         patch.object(a.holst,"Desktop") as desktop, patch.object(a,"generate",return_value=(
             [dict(question="a < b?",answer="SECRET"),dict(question="2+2?",answer="4")],"")):
        cal._holst_pool = pool
        db = a.holst.connect_db()
        db.execute("INSERT INTO pairs VALUES(?,?,?,?,?,?,?)",(board,"TestA","token","date","fid","hw",""))
        db.commit()
        db.close()
        client = desktop.return_value
        client.run.side_effect = [dict(text=[],visual=False),dict(ids=["1","2"])]
        agent = a.Assistant(cal)
        engine.setInitialProperties({"agent":agent})
        engine.load(QUrl.fromLocalFile(str(qml/"AssistantWindow.qml")))
        win = engine.rootObjects()[0]
        win.launch()
        QTest.qWait(120)
        assert win.isVisible() and agent.name=="TestA"
        assert agent.send("two")
        for _ in range(100):
            QTest.qWait(20)
            if not agent.busy: break
        assert not agent.error,agent.error
        code = client.run.call_args.args[0]
        assert 'createText({html,textColor:"#162A46",fill:"#FFE0A1",fontSize:24}' in code
        assert 'if(n.absoluteBounds.width>maxWidth)' in code
        assert "SECRET" not in code and "fid" in code and "&lt;" in code
        assert "SECRET" in agent.messages[-1]["text"]
        QTest.qWait(150)
        if os.getenv("AI_PREVIEW"):
            win.grabWindow().scaledToWidth(350).save(os.environ["AI_PREVIEW"])
        agent.choose("TestB")
        assert not agent.messages
        agent.choose("TestA")
        assert len(agent.messages)==2
        client.image.assert_not_called()
        client.connect.assert_called_once_with(board)
        client.reset_mock()
        client.run.side_effect = [dict(ids=["new","home"]),dict(text=[],visual=True),dict(ids=["3","4"])]
        _, status = a.execute(board,"new-lesson","01.01.2027","two",{},[],
                              frame_sizes=cal.frame_size_overrides())
        assert status.startswith("Добавлено"),status
        create = client.run.call_args_list[0].args[0]
        assert json.loads(create.removeprefix("const p=").split(";\n", 1)[0])["sizes"]["lessonWidth"] == 1234
        client.connect.assert_called_once_with(board)
        client.image.assert_called_once_with("new")
        win.close()
        del engine
    print("OK")

if __name__ == "__main__":
    test_assistant()
