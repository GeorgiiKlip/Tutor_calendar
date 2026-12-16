import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts
import QtQuick.Dialogs
import QtCore

ApplicationWindow {
    id: win
    required property var agent
    readonly property var s: agent.state
    property string previous: ""
    property var drafts: ({})
    title: "AI-помощник · " + s.name
    width: 580
    height: 760
    minimumWidth: 450
    minimumHeight: 520
    color: "#f3f6fa"
    Material.accent: "#275caa"
    font.family: "Segoe UI"
    flags: Qt.Window | (pin.checked ? Qt.WindowStaysOnTopHint : 0)

    Settings {
        category: "lessonAssistant"
        property alias fastMode: speed.checked
    }
    function launch() {
        if (!visible) agent.refresh()
        showNormal()
        raise()
        requestActivate()
        input.forceActiveFocus()
    }
    function submit() {
        if (agent.send(input.text.trim(), speed.checked)) input.clear()
    }
    Connections {
        target: win.agent
        function onChanged() {
            if (win.previous !== win.s.name) {
                win.drafts[win.previous] = input.text
                win.previous = win.s.name
                input.text = win.drafts[win.previous] || ""
            }
            Qt.callLater(messages.positionViewAtEnd)
        }
    }
    FileDialog {
        id: picker
        fileMode: FileDialog.OpenFiles
        nameFilters: ["Материалы (*.jpg *.jpeg *.png *.bmp *.webp *.pdf *.docx *.txt *.md *.csv *.py)"]
        onAccepted: selectedFiles.forEach(url => win.agent.attach(url))
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 6
        RowLayout {
            ComboBox {
                Layout.fillWidth: true
                model: win.s.names
                currentIndex: win.s.names.indexOf(win.s.name)
                enabled: !win.s.busy
                onActivated: win.agent.choose(currentText)
            }
            Button {
                id: speed
                checked: true
                text: "Fast 2×"
                checkable: true
                highlighted: checked
                enabled: !win.s.busy
                ToolTip.visible: hovered
                ToolTip.text: "Ускоренный режим Sol расходует больше лимита подписки"
            }
            Button { id: pin; text: "Поверх окон"; checkable: true; highlighted: checked }
        }
        Label {
            Layout.fillWidth: true
            text: win.s.target || "Нет занятий в расписании. Обновите календарь."
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: win.s.valid ? "#365475" : "#a13b29"
        }
        ListView {
            id: messages
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 10
            model: win.s.messages
            ScrollBar.vertical: ScrollBar {}
            Label {
                anchors.centerIn: parent
                visible: !messages.count
                width: parent.width - 35
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                color: "#516580"
                text: "Опишите задание или приложите пример.\nУсловия сразу появятся во фрейме урока Holst.\nКраткие ответы увидите только вы."
            }
            delegate: Rectangle {
                required property var modelData
                readonly property bool mine: modelData.role === "Вы"
                width: messages.width - 40
                x: mine ? 30 : 0
                height: body.implicitHeight + 24
                radius: 14
                color: mine ? "#deebfd" : "white"
                Column {
                    id: body
                    x: 14; y: 12; width: parent.width - 28
                    spacing: 6
                    Label { text: modelData.role + "  ·  " + modelData.stamp; color: "#285690"; font.bold: true }
                    TextEdit {
                        width: parent.width
                        text: modelData.text
                        textFormat: TextEdit.PlainText
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.Wrap
                        color: "#162a46"
                        font.pixelSize: 16
                    }
                    Label {
                        visible: !!text
                        text: modelData.status
                        textFormat: Text.PlainText
                        width: parent.width
                        wrapMode: Text.Wrap
                        color: text.startsWith("Отправка") ? "#a13b29" : "#386a62"
                    }
                }
            }
        }
        Label {
            visible: !!text
            text: win.s.busy ? "Sol готовит ответ · Holst…" : win.s.error
            textFormat: Text.PlainText
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: win.s.busy ? "#275caa" : "#a13b29"
        }
        ListView {
            Layout.fillWidth: true
            Layout.preferredHeight: 46
            visible: count > 0
            orientation: ListView.Horizontal
            clip: true
            model: win.s.files
            delegate: Button {
                required property int index
                required property string modelData
                text: modelData + "  ×"
                enabled: !win.s.busy
                onClicked: win.agent.discard(index)
            }
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: 110
            TextArea {
                id: input
                placeholderText: "Например, составь ещё три задачи посложнее"
                wrapMode: TextArea.Wrap
                Keys.onPressed: event => {
                    if (event.matches(StandardKey.Paste) && win.agent.pasteImage()) event.accepted = true
                    if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                            && (event.modifiers & Qt.ControlModifier)) {
                        event.accepted = true
                        if (sendButton.enabled) win.submit()
                    }
                }
            }
        }
        RowLayout {
            Button { text: "Прикрепить"; enabled: !win.s.busy; onClicked: picker.open() }
            Item { Layout.fillWidth: true }
            Button {
                id: sendButton
                text: "Отправить · Ctrl+Enter"
                highlighted: true
                enabled: win.s.valid && !win.s.busy && !!input.text.trim()
                onClicked: win.submit()
            }
        }
    }
}
