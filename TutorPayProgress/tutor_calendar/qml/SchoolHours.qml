import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

Dialog {
    id: dialog
    required property var controller
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    background: Rectangle { color: "white"; radius: 16 }
    onAboutToShow: if (!busy) resetResult()
    title: "Сверка часов"
    width: 590
    height: Math.min(640, parent.height - 16)
    property bool busy: false
    property bool ready: false
    property string errorText: ""
    property string sourceNote: ""
    property string exportMessage: ""
    property bool exportFailed: false
    property bool copied: false
    property var rows: []
    readonly property string summary: line("UNEXT") + "\n" + line("Мефодий")

    function line(school) {
        let minutes = 0
        for (const row of rows)
            if (row.included && row.school === school) minutes += row.minutes
        return Math.floor(minutes * 100 / 45) / 100 + " ак ч " + school
    }
    function resetResult() {
        ready = false
        copied = false
        errorText = ""
        sourceNote = ""
        exportMessage = ""
        rows = []
    }
    function generate() {
        resetResult()
        busy = true
        controller.requestSchoolHours(year.value, month.currentIndex + 1,
                                      half.currentIndex === 1, localOnly.checked)
    }
    Component.onCompleted: {
        const now = new Date()
        const last = new Date(now.getFullYear(), now.getMonth(), now.getDate() <= 15 ? 0 : 15)
        year.value = last.getFullYear()
        month.currentIndex = last.getMonth()
        half.currentIndex = last.getDate() > 15 ? 1 : 0
    }
    Connections {
        target: dialog.controller
        function onSchoolReady(items, error, sourceNote) {
            dialog.busy = false
            dialog.errorText = error
            dialog.sourceNote = sourceNote
            dialog.rows = items
            dialog.ready = !error
        }
    }
    FileDialog {
        id: excelFile
        title: "Сохранить сверку часов"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Книга Excel (*.xlsx)"]
        defaultSuffix: "xlsx"
        onAccepted: {
            const error = dialog.controller.exportSchoolHours(
                selectedFile, year.value, month.currentIndex + 1, half.currentIndex === 1,
                dialog.rows, dialog.sourceNote)
            dialog.exportFailed = !!error
            dialog.exportMessage = error || "Файл Excel сохранён."
        }
    }
    contentItem: ColumnLayout {
        spacing: 6
        RowLayout {
            enabled: !dialog.busy
            ComboBox {
                id: month
                Layout.fillWidth: true
                model: ["Январь","Февраль","Март","Апрель","Май","Июнь",
                        "Июль","Август","Сентябрь","Октябрь","Ноябрь","Декабрь"]
                onActivated: dialog.resetResult()
            }
            SpinBox {
                id: year
                from: 1900
                to: 9999
                textFromValue: value => String(value)
                onValueModified: dialog.resetResult()
            }
            ComboBox {
                id: half
                Layout.preferredWidth: 140
                model: ["1–15", "16–конец"]
                displayText: periodText(currentIndex)
                function periodText(i) {
                    return i === 0 ? "1–15" : "16–" + new Date(year.value, month.currentIndex + 1, 0).getDate()
                }
                delegate: ItemDelegate {
                    required property int index
                    width: half.width
                    text: half.periodText(index)
                    highlighted: half.highlightedIndex === index
                }
                onActivated: dialog.resetResult()
            }
        }
        CheckBox {
            id: localOnly
            text: "Только локальные данные"
            checked: false
            enabled: !dialog.busy
            onToggled: dialog.resetResult()
        }
        RowLayout {
            Button {
                text: dialog.busy ? "Загрузка…" : "Сформировать"
                highlighted: true
                background: Rectangle {
                    radius: 8
                    color: !parent.enabled ? "#e1e6ed" : parent.down ? "#19427d" : "#275caa"
                }
                enabled: !dialog.busy
                onClicked: dialog.generate()
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: "1 ак ч = 45 минут. Прошедшие уроки без отметки включены."
            }
        }
        Label {
            visible: !!dialog.sourceNote
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            text: dialog.sourceNote
        }
        Label {
            visible: !dialog.ready || !dialog.rows.length
            Layout.fillWidth: true
            Layout.fillHeight: true
            wrapMode: Text.Wrap
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: Text.AlignHCenter
            textFormat: Text.PlainText
            text: dialog.errorText || (dialog.busy ? "Читаю календарь iCloud…" :
                dialog.ready ? "За этот период занятий нет." : "Выберите период и нажмите «Сформировать».")
        }
        ListView {
            id: list
            visible: dialog.ready && count > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            ScrollBar.vertical: ScrollBar {}
            model: dialog.rows
            delegate: CheckBox {
                required property var modelData
                required property int index
                width: list.width - 12
                checked: modelData.included
                text: modelData.label + " · " + modelData.minutes + " мин · " + modelData.status
                contentItem: Label {
                    leftPadding: parent.indicator.width + parent.spacing
                    verticalAlignment: Text.AlignVCenter
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    text: parent.text
                }
                onToggled: {
                    dialog.rows[index].included = checked
                    dialog.rowsChanged()
                    dialog.copied = false
                    dialog.exportMessage = ""
                }
            }
        }
        Label {
            visible: !!dialog.exportMessage
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            color: dialog.exportFailed ? "#b83232" : "#236641"
            text: dialog.exportMessage
        }
        RowLayout {
            Label {
                Layout.fillWidth: true
                font.pixelSize: 17
                font.bold: true
                text: dialog.ready ? dialog.summary : ""
            }
            Button {
                text: dialog.copied ? "Скопировано" : "Копировать"
                enabled: dialog.ready
                onClicked: {
                    dialog.controller.copySchoolHours(dialog.summary)
                    dialog.copied = true
                }
            }
            Button {
                text: "Скачать Excel"
                enabled: dialog.ready
                onClicked: {
                    dialog.exportMessage = ""
                    excelFile.selectedFile = dialog.controller.schoolHoursExportUrl(
                        year.value, month.currentIndex + 1, half.currentIndex === 1)
                    excelFile.open()
                }
            }
            Button { text: "Закрыть"; onClicked: dialog.close() }
        }
    }
}
