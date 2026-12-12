import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property var controller
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(880, parent.width - 32)
    height: Math.min(700, parent.height - 32)
    modal: true
    title: "Сверка оплат Авито"
    standardButtons: Dialog.Close
    contentItem: ColumnLayout {
        RowLayout {
            Label { Layout.fillWidth: true; text: controller.bankNotice; wrapMode: Text.Wrap }
            Button { text: "Обновить"; enabled: !controller.bankBusy; onClicked: controller.syncIncome() }
        }
        TabBar {
            id: tabs
            Layout.fillWidth: true
            TabButton { text: "На проверку · " + controller.incomeList.length }
            TabButton { text: "Обработанные · " + controller.processedList.length }
            TabButton { text: "Плательщики · " + controller.payerLinks.length }
        }
        TextField {
            id: query
            Layout.fillWidth: true
            placeholderText: "Поиск по имени, дате или сумме"
        }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 10
            ScrollBar.vertical: ScrollBar {}
            model: (tabs.currentIndex === 2 ? controller.payerLinks :
                    tabs.currentIndex === 1 ? controller.processedList : controller.incomeList)
                .filter(row => (typeof row === "string" ? row : row.label + " " + row.student)
                    .toLowerCase().includes(query.text.trim().toLowerCase()))
            delegate: Loader {
                required property var modelData
                width: list.width - 16
                sourceComponent: typeof modelData === "string" ? bindingRow : modelData.processed ? processedRow : transferRow
            }
            Label { anchors.centerIn: parent; visible: !list.count; text: "Список пуст" }
        }
    }
    Component {
        id: processedRow
        RowLayout {
            id: record
            property var entry: parent.modelData
            Label {
                Layout.fillWidth: true
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                text: record.entry.label + "\n" + record.entry.student
            }
            Button {
                text: record.entry.student === "Пропущено" ? "Вернуть на проверку" : "Отменить привязку"
                enabled: !controller.bankBusy
                onClicked: controller.undoIncome(record.entry.id)
            }
        }
    }
    Dialog {
        id: split
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        width: Math.min(540, parent.width - 30)
        height: Math.min(580, parent.height - 30)
        property var entry: ({})
        property var dataSet: ({options: [], students: [], total: 0})
        property var selected: []
        readonly property int rest: dataSet.total - selected.reduce((sum, row) => sum + row.cents, 0)
        title: "Оплата нескольких занятий"
        function choose(row) {
            entry = row
            dataSet = controller.splitOptions(row.id)
            selected = []
            saveParent.checked = false
            student.currentIndex = dataSet.students.indexOf(row.student)
            open()
        }
        contentItem: ColumnLayout {
            Label { text: split.entry.label || ""; textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap }
            ComboBox {
                id: student
                Layout.fillWidth: true
                model: split.dataSet.students
                displayText: currentIndex >= 0 ? currentText : count ? "Выберите ученика" : "Нет подходящих занятий"
                onActivated: split.selected = []
            }
            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: split.dataSet.options.filter(o => o.student === student.currentText)
                ScrollBar.vertical: ScrollBar {}
                delegate: CheckDelegate {
                    required property var modelData
                    width: ListView.view.width
                    text: modelData.label
                    checked: split.selected.some(o => o.key === modelData.key)
                    onToggled: split.selected = checked ? split.selected.concat([modelData])
                        : split.selected.filter(o => o.key !== modelData.key)
                }
            }
            Label {
                text: "Выбрано " + split.selected.length + "  ·  " + (split.dataSet.total - split.rest)/100
                    + " ₽  ·  " + (split.rest < 0 ? "Сверх суммы " : "Осталось ") + Math.abs(split.rest)/100 + " ₽"
                color: split.rest < 0 ? "#ad3636" : "#217044"
            }
            CheckBox { id: saveParent; visible: !!split.entry.payer; text: "Запомнить плательщика для подсказок" }
            RowLayout {
                Button { text: "Отмена"; onClicked: split.close() }
                Button {
                    highlighted: true
                    text: "Подтвердить оплату"
                    enabled: !controller.bankBusy && split.selected.length >= 2 && split.rest === 0
                    onClicked: {
                        controller.splitIncome(split.entry.id, split.selected.map(o => o.key),
                                               saveParent.checked, split.dataSet.total)
                        split.close()
                    }
                }
            }
        }
    }
    Component {
        id: bindingRow
        RowLayout {
            property string entry: parent.modelData
            Label { Layout.fillWidth: true; text: parent.entry; textFormat: Text.PlainText }
            Button { text: "Забыть"; enabled: !controller.bankBusy; onClicked: controller.forgetPayer(parent.entry) }
        }
    }
    Component {
        id: transferRow
        Frame {
            id: card
            property var entry: parent.modelData
            ColumnLayout {
                anchors.fill: parent
                Label {
                    Layout.fillWidth: true
                    font.bold: true
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    text: card.entry.label + (card.entry.student ? "  →  " + card.entry.student : "")
                }
                Label {
                    visible: !!card.entry.ambiguous
                    text: "Сумма подходит нескольким ученикам. Проверьте выбранное занятие."
                    color: "#ac5500"
                }
                Label {
                    Layout.fillWidth: true
                    visible: !!text
                    textFormat: Text.PlainText
                    text: card.entry.history
                    color: "#516579"
                    wrapMode: Text.Wrap
                }
                RowLayout {
                    ComboBox {
                        id: choice
                        Layout.fillWidth: true
                        model: card.entry.choices
                        currentIndex: card.entry.suggestedIndex
                        displayText: currentIndex >= 0 ? currentText :
                            count ? "Выберите занятие" : "Нет занятий на эту сумму"
                    }
                    Button {
                        text: "Подтвердить"
                        enabled: !controller.bankBusy && choice.currentIndex >= 0
                        onClicked: controller.linkIncome(card.entry.id, card.entry.keys[choice.currentIndex], remember.checked)
                    }
                    Button {
                        text: "Пропустить"
                        enabled: !controller.bankBusy
                        onClicked: controller.linkIncome(card.entry.id, "", false)
                    }
                }
                Button {
                    text: "Несколько занятий"
                    enabled: !controller.bankBusy
                    onClicked: split.choose(card.entry)
                }
                CheckBox {
                    id: remember
                    visible: !!card.entry.payer && card.entry.choices.length > 0
                    text: "Запомнить плательщика для подсказок"
                }
            }
        }
    }
}
