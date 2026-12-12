import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from .week_window import CalendarController


def run(qml_file, property_name, create_controller):
    QQuickStyle.setStyle("Material")
    app = QGuiApplication(sys.argv)
    app.setOrganizationName("TutorCalendar")
    app.setApplicationName("Кабинет репетитора")
    engine = QQmlApplicationEngine()
    try:
        controller = create_controller()
    except Exception as error:
        engine.setInitialProperties({"message": str(error)})
        engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("qml") / "StartupError.qml")))
        if engine.rootObjects():
            app.exec()
        return 1
    engine.setInitialProperties({property_name: controller})
    engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("qml") / qml_file)))
    if not engine.rootObjects():
        return 1
    result = app.exec()
    del engine
    return result


def main():
    return run("Main.qml", "calendar", CalendarController)
