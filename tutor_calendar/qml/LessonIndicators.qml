import QtQuick
import QtQuick.Controls

Row {
    id: indicators
    required property var lesson
    spacing: 2
    Label {
        text: ({"Проведено": "✓", "Запланировано": "◷", "Отменено": "×", "Платная отмена": "●"})[indicators.lesson.status] || "○"
        color: indicators.lesson.color
        font.bold: true
        Accessible.name: indicators.lesson.markerStatus
    }
    Label {
        visible: !!indicators.lesson.action
        text: indicators.lesson.actionDone ? "✓" : "×"
        color: indicators.lesson.actionDone ? "#29845a" : "#c73740"
        font.bold: true
        Accessible.name: indicators.lesson.action + (indicators.lesson.actionDone ? " — выполнено" : " — не выполнено")
    }
}
