import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window
    required property string message
    visible: true
    title: "Ошибка запуска Tutor Calendar"
    width: 460
    height: 200
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        Label {
            Layout.fillWidth: true
            Layout.fillHeight: true
            text: window.message
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
        }
        Button { text: "Закрыть"; onClicked: window.close() }
    }
}
