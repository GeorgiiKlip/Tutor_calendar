import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: journal
    required property var entries
    required property string selectedKey
    signal selected(string key)
    color: "white"
    radius: 12
    border.color: "#dfe7ef"
    readonly property var columns: [
        {key:"dateLabel", label:"Дата", size:110},
        {key:"title", label:"Занятие", size:180},
        {key:"amount", label:"Сумма", size:80},
        {key:"source", label:"Откуда", size:94},
        {key:"payment", label:"Оплата", size:112},
        {key:"report", label:"Отчёт", size:116}
    ]
    property var filters: ({})
    function value(row, key) {
        if (key === "report")
            return row.mefodiy ? (row.reported ? "Заполнен" : "Не заполнен") : "—"
        return row[key] || "—"
    }
    readonly property var filtered: entries.filter(row =>
        (row.title + " " + (row.student || "")).toLocaleLowerCase().includes(search.text.trim().toLocaleLowerCase()) &&
        Object.keys(filters).every(key => filters[key].includes(value(row, key))))
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 10
        RowLayout {
            TextField { id: search; Layout.fillWidth: true; placeholderText: "Поиск по ученику или занятию за неделю" }
            Button {
                visible: search.text.length > 0 || Object.keys(journal.filters).length > 0
                text: "Сбросить всё"
                onClicked: { search.clear(); journal.filters = {} }
            }
        }
        Flow {
            Layout.fillWidth: true
            visible: Object.keys(journal.filters).length > 0
            spacing: 4
            Repeater {
                model: journal.columns.filter(column => journal.filters[column.key] !== undefined)
                delegate: Button {
                    required property var modelData
                    readonly property string values: (journal.filters[modelData.key] || []).join(", ") || "ничего не выбрано"
                    text: modelData.label + ": " + values + " ×"
                    width: Math.min(implicitWidth, parent.width)
                    ToolTip.visible: hovered
                    ToolTip.text: text
                    onClicked: {
                        const next = Object.assign({}, journal.filters)
                        delete next[modelData.key]
                        journal.filters = next
                    }
                }
            }
        }
        Flickable {
            id: viewport
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: Math.max(width, 720)
            contentHeight: height
            flickableDirection: Flickable.HorizontalFlick
            ScrollBar.horizontal: ScrollBar {}
            ColumnLayout {
                width: viewport.contentWidth
                height: viewport.height - 10
                spacing: 0
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Repeater {
                        model: journal.columns
                        delegate: Button {
                            required property var modelData
                            Layout.preferredWidth: modelData.size
                            Layout.fillWidth: modelData.key === "title"
                            flat: true
                            highlighted: journal.filters[modelData.key] !== undefined
                            text: modelData.label + (modelData.key === "amount" ? "" : " ▾")
                            enabled: modelData.key !== "amount"
                            onClicked: picker.edit(modelData)
                        }
                    }
                }
                ListView {
                    id: list
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: journal.filtered
                    ScrollBar.vertical: ScrollBar {}
                    Label { anchors.centerIn: parent; visible: list.count === 0; text: journal.entries.length ? "По выбранным условиям занятий нет" : "На этой неделе занятий нет" }
                    delegate: Column {
                        id: item
                        required property int index
                        required property var modelData
                        width: list.width
                        Rectangle {
                            width: parent.width
                            visible: item.index === 0 || journal.filtered[item.index - 1]?.dateLabel !== item.modelData.dateLabel
                            height: visible ? 25 : 0
                            color: item.modelData.isToday ? "#b3dbcb" : item.index === 0 ? "#dce9fb" : "#f1f4f8"
                            Label {
                                anchors.verticalCenter: parent.verticalCenter
                                x: 8
                                text: (item.index === 0 ? "Неделя с " + journal.entries[0].weekStart + "   |   " : "")
                                    + item.modelData.weekday + " · " + item.modelData.dateLabel
                                font.bold: item.index === 0
                                color: "#375271"
                            }
                        }
                        ItemDelegate {
                            width: parent.width
                            padding: 0
                            highlighted: item.modelData.key === journal.selectedKey
                            background: Rectangle {
                                color: parent.highlighted ? "#dce9fb" : item.modelData.isToday ? "#eef8f3" : "transparent"
                            }
                            onClicked: journal.selected(item.modelData.key)
                            contentItem: RowLayout {
                                spacing: 2
                                Repeater {
                                    model: journal.columns
                                    delegate: Item {
                                        id: cell
                                        required property var modelData
                                        readonly property bool statusCell: (modelData.key === "payment" || modelData.key === "report")
                                            && journal.value(item.modelData, modelData.key) !== "—"
                                        readonly property bool needsAction: modelData.key === "payment"
                                            ? item.modelData.avito && !item.modelData.paid
                                            : item.modelData.mefodiy && !item.modelData.reported
                                        Layout.preferredWidth: modelData.size
                                        Layout.fillWidth: modelData.key === "title"
                                        implicitHeight: cellLabel.implicitHeight + 8
                                        Rectangle {
                                            anchors.fill: cellLabel
                                            visible: cell.statusCell
                                            radius: 5
                                            color: cell.needsAction ? "#f8d8d8" : "#d8efe0"
                                        }
                                        LessonIndicators {
                                            id: indicators
                                            visible: cell.modelData.key === "title"
                                            anchors.verticalCenter: parent.verticalCenter
                                            lesson: item.modelData
                                        }
                                        Label {
                                            id: cellLabel
                                            x: indicators.visible ? indicators.width + 6 : cell.statusCell ? 0 : 6
                                            anchors.verticalCenter: parent.verticalCenter
                                            width: Math.min(implicitWidth, parent.width - x)
                                            padding: cell.statusCell ? 4 : 0
                                            leftPadding: cell.statusCell ? 8 : 0
                                            rightPadding: leftPadding
                                            elide: Text.ElideRight
                                            textFormat: Text.PlainText
                                            color: !cell.statusCell ? "#20364c" : cell.needsAction ? "#942d2d" : "#216548"
                                            text: cell.modelData.key === "dateLabel" ? item.modelData.time
                                                : journal.value(item.modelData, cell.modelData.key)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    Dialog {
        id: picker
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: 340
        modal: true
        property string field
        property var options: []
        property var chosen: []
        function edit(column) {
            field = column.key
            title = column.label
            options = Array.from(new Set(journal.entries.map(row => journal.value(row, field))))
            chosen = (journal.filters[field] || options).slice()
            lookup.clear()
            open()
        }
        ColumnLayout {
            anchors.fill: parent
            TextField { id: lookup; Layout.fillWidth: true; placeholderText: "Найти значение" }
            CheckBox {
                text: "Выбрать все"
                checked: picker.chosen.length === picker.options.length
                onClicked: picker.chosen = checked ? picker.options.slice() : []
            }
            ListView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(230, count * 44)
                clip: true
                model: picker.options.filter(v => v.toLocaleLowerCase().includes(lookup.text.toLocaleLowerCase()))
                ScrollBar.vertical: ScrollBar {}
                delegate: CheckDelegate {
                    required property string modelData
                    width: ListView.view.width
                    height: 44
                    text: modelData
                    checked: picker.chosen.includes(modelData)
                    onClicked: picker.chosen = checked ? picker.chosen.concat([modelData]) : picker.chosen.filter(v => v !== modelData)
                }
            }
            RowLayout {
                Button { text: "Отмена"; onClicked: picker.close() }
                Button {
                    text: "Применить"; highlighted: true
                    onClicked: {
                        const next = Object.assign({}, journal.filters)
                        if (picker.chosen.length === picker.options.length)
                            delete next[picker.field]
                        else
                            next[picker.field] = picker.chosen.slice()
                        journal.filters = next
                        picker.close()
                    }
                }
            }
        }
    }
}
