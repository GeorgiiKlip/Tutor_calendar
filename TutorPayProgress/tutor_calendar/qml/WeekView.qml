import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: view
    required property var stateData
    required property string selectedKey
    signal selected(string key)
    required property var calendar
    property double now: Date.now()
    Timer { interval: 30000; running: true; repeat: true; onTriggered: view.now = Date.now() }
    signal requestChat(var lesson)
    signal requestCall(var lesson)
    readonly property int gutter: 52
    readonly property real hourHeight: 58
    readonly property var weekdays: ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    color: "white"
    radius: 12
    border.color: "#dfe7ef"

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 1
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 45
            Layout.minimumHeight: 45
            Layout.maximumHeight: 45
            spacing: 0
            Item { Layout.preferredWidth: view.gutter }
            Repeater {
                model: view.stateData.days
                delegate: Rectangle {
                    required property int index
                    required property string modelData
                    Layout.preferredWidth: 1
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    color: index === view.stateData.today ? "#e7f0ff" : "transparent"
                    Label {
                        anchors.centerIn: parent
                        text: view.weekdays[parent.index] + " " + parent.modelData
                        font.weight: Font.DemiBold
                        color: "#253b52"
                    }
                }
            }
        }
        ScrollView {
            id: scroller
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            clip: true
            contentWidth: availableWidth
            contentHeight: grid.height
            ScrollBar.vertical.policy: contentHeight > availableHeight ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            Item {
                id: grid
                width: scroller.availableWidth
                height: (view.stateData.lastHour - view.stateData.firstHour) * view.hourHeight
                readonly property real dayWidth: (width - view.gutter) / 7
                Repeater {
                    model: 7
                    delegate: Rectangle {
                        required property int index
                        x: view.gutter + index * grid.dayWidth
                        width: grid.dayWidth
                        height: grid.height
                        color: index === view.stateData.today ? "#f0f6ff" : index > 4 ? "#f7f9fc" : "white"
                        Rectangle { width: 1; height: parent.height; color: "#e2e9f1" }
                    }
                }
                Repeater {
                    model: view.stateData.lastHour - view.stateData.firstHour
                    delegate: Item {
                        required property int index
                        y: index * view.hourHeight
                        width: grid.width
                        Label {
                            x: 8; y: 2
                            color: "#53677e"
                            text: String(view.stateData.firstHour + parent.index).padStart(2, "0") + ":00"
                        }
                        Rectangle { x: view.gutter; width: parent.width - x; height: 1; color: "#e2e9f1" }
                    }
                }
                Repeater {
                    model: view.stateData.lessons
                    delegate: AbstractButton {
                        id: event
                        readonly property bool compact: width < 104 || height < 37
                        required property var modelData
                        readonly property real laneWidth: grid.dayWidth / modelData.lanes
                        x: view.gutter + modelData.day * grid.dayWidth + modelData.lane * laneWidth + 2
                        y: (modelData.start / 60 - view.stateData.firstHour) * view.hourHeight
                        width: Math.max(1, laneWidth - 4)
                        height: Math.max(3, (modelData.end - modelData.start) / 60 * view.hourHeight)
                        clip: true
                        hoverEnabled: true
                        Accessible.name: modelData.time + ", " + modelData.title + ", " + modelData.markerStatus
                        onClicked: view.selected(modelData.key)
                        ToolTip.visible: (hovered || activeFocus) && !statusMarker.hovered
                        ToolTip.text: modelData.title + " · " + modelData.time + " · " + modelData.markerStatus
                        background: Rectangle {
                            radius: 6
                            readonly property bool emphasized: event.modelData.key === view.selectedKey || event.hovered
                            color: event.modelData.group === "avito" ? (emphasized ? "#f8ddc1" : "#faead8")
                                 : event.modelData.group === "school" ? (emphasized ? "#e4d7f6" : "#efe7fa")
                                 : emphasized ? "#d6e6ff" : "#e9f1ff"
                            border.color: event.activeFocus || event.modelData.key === view.selectedKey
                                ? (event.modelData.group === "avito" ? "#a56028" : event.modelData.group === "school" ? "#7954a6" : "#275caa")
                                : "transparent"
                        }
                        contentItem: Item {
                            Label {
                                x: statusMarker.width
                                width: Math.max(0, parent.width - x - 44)
                                height: parent.height / 2
                                visible: !event.compact
                                text: event.modelData.time
                                font.pixelSize: 11
                                fontSizeMode: Text.HorizontalFit
                                minimumPixelSize: 8
                                elide: Text.ElideRight
                                verticalAlignment: Text.AlignVCenter
                                color: "#20364c"
                            }
                            Label {
                                x: event.compact ? statusMarker.width : 4
                                y: event.compact ? 0 : parent.height / 2
                                height: parent.height - y
                                width: Math.max(0, parent.width - x - (event.compact ? 1 : 46))
                                text: event.modelData.student || event.modelData.title
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                font.pixelSize: 12
                                verticalAlignment: Text.AlignVCenter
                                color: "#20364c"
                            }
                        }
                        CheckBox {
                            id: homework
                            visible: !event.compact
                            anchors.right: parent.right
                            anchors.top: parent.top
                            width: 44; height: parent.height / 2
                            padding: 0
                            checked: event.modelData.given
                            Accessible.name: "ДЗ выдано"
                            onClicked: view.calendar.setHomework(event.modelData.key, checked)
                            indicator: Item {}
                            contentItem: Label {
                                text: homework.checked ? "☑ ДЗ" : "☐ ДЗ"
                                font.pixelSize: 12
                                font.bold: true
                                color: homework.checked ? "#16704a" :
                                    event.modelData.status === "Проведено" && view.now >= event.modelData.endsAt ? "#bd5000" : "#43586c"
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                            background: Rectangle { radius: 4; color: homework.hovered ? "#88ffffff" : "transparent" }
                        }
                        ToolButton {
                            id: statusMarker
                            anchors.left: parent.left
                            anchors.top: parent.top
                            readonly property var lesson: event.modelData
                            readonly property string actionTitle: lesson.avito ? "Оплата" : lesson.mefodiy ? "Отчёт" : ""
                            readonly property bool done: lesson.avito ? lesson.paid : lesson.mefodiy && lesson.reported
                            readonly property string description: lesson.markerStatus + (actionTitle ? "\n" + actionTitle + (done ? " — выполнено" : " — не выполнено") : "")
                            width: 20; height: Math.min(22, parent.height)
                            padding: 0
                            enabled: !view.calendar.saving
                            Accessible.name: "Статус занятия: " + description
                            hoverEnabled: true
                            ToolTip.visible: hovered && !statusMenu.opened
                            ToolTip.text: description
                            background: Item {}
                            contentItem: Label {
                                readonly property bool missing: statusMarker.actionTitle !== "" && statusMarker.lesson.status === "Проведено"
                                text: statusMarker.done ? "✓" : missing ? "×" :
                                      ({"Проведено": "✓", "Запланировано": "◷", "Отменено": "×", "Платная отмена": "●"})[statusMarker.lesson.status] || "○"
                                color: statusMarker.done ? "#29845a" : missing ? "#c73740" : statusMarker.lesson.color
                                font.bold: true
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                            onClicked: statusMenu.open()
                            Menu {
                                id: statusMenu
                                Instantiator {
                                    model: event.modelData.statuses
                                    delegate: MenuItem {
                                        required property string modelData
                                        text: modelData
                                        checked: event.modelData.status === modelData
                                        onTriggered: view.calendar.setStatus(event.modelData.key, modelData)
                                    }
                                    onObjectAdded: (index, item) => statusMenu.insertItem(index, item)
                                    onObjectRemoved: (index, item) => statusMenu.removeItem(item)
                                }
                            }
                        }
                        Row {
                            visible: !event.compact
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            height: parent.height / 2
                            Repeater {
                                model: ["✈", "▶"]
                                delegate: ToolButton {
                                    required property int index
                                    required property string modelData
                                    width: 23; height: parent.height
                                    padding: 0
                                    Accessible.name: index === 0 ? "Telegram" : "Начать урок"
                                    ToolTip.visible: hovered
                                    ToolTip.text: index === 0 ? "Telegram" :
                                        event.modelData.call && event.modelData.board ? "Телемост и Холст" :
                                        event.modelData.call ? "Телемост" : event.modelData.board ? "Холст" : "Настроить ссылки"
                                    contentItem: Label {
                                        text: modelData
                                        font.pixelSize: 14
                                        color: index === 0 ? "#087cab" : "#2456a2"
                                        horizontalAlignment: Text.AlignHCenter
                                        verticalAlignment: Text.AlignVCenter
                                    }
                                    background: Rectangle { radius: 5; color: parent.hovered ? "white" : "#55ffffff" }
                                    onClicked: index === 0 ? view.requestChat(event.modelData) : view.requestCall(event.modelData)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
