import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window
    required property var payments
    property var selection: []
    readonly property var filtered: payments.entries.filter(row =>
        row.name.toLocaleLowerCase().includes(query.text.trim().toLocaleLowerCase())
        && (filter.currentIndex === 0 || filter.currentText === row.payment))
    visible: true
    title: "Оплата занятий с Авито"
    width: 920
    height: 560
    minimumWidth: 700
    minimumHeight: 400
    color: "#f3f6fa"
    onFilteredChanged: {
        const visibleKeys = new Set(filtered.map(row => row.key))
        selection = selection.filter(key => visibleKeys.has(key))
    }
    Connections {
        target: window.payments
        function onError(title, message) {
            errorDialog.title = title
            errorText.text = message
            errorDialog.open()
        }
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        RowLayout {
            Layout.fillWidth: true
            TextField { id: first; text: window.payments.first; Accessible.name: "Начало периода, ГГГГ-ММ-ДД" }
            TextField { id: last; text: window.payments.last; Accessible.name: "Конец периода, ГГГГ-ММ-ДД" }
            Button {
                text: "Синхронизировать"
                enabled: !window.payments.busy
                onClicked: window.payments.sync(first.text, last.text)
            }
            Item { Layout.fillWidth: true }
            Button { text: "Открыть Excel"; onClicked: window.payments.openExcel() }
        }
        RowLayout {
            Layout.fillWidth: true
            TextField { id: query; Layout.fillWidth: true; placeholderText: "Имя или название занятия" }
            ComboBox { id: filter; model: window.payments.filters }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 12
            Layout.rightMargin: 12
            Item { Layout.preferredWidth: 45 }
            Label { text: "Дата и время (МСК)"; Layout.preferredWidth: 150 }
            Label { text: "Ученик / занятие"; Layout.fillWidth: true }
            Label { text: "Оплата"; Layout.preferredWidth: 90 }
            Label { text: "Сумма, ₽"; Layout.preferredWidth: 80 }
        }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: window.filtered
            ScrollBar.vertical: ScrollBar {}
            delegate: CheckDelegate {
                id: row
                required property var modelData
                width: list.width
                checked: window.selection.includes(modelData.key)
                Accessible.name: modelData.date + " " + modelData.name
                onToggled: {
                    const key = modelData.key
                    window.selection = checked ? window.selection.concat([key]) : window.selection.filter(item => item !== key)
                }
                indicator: CheckBox {
                    x: 5
                    anchors.verticalCenter: parent.verticalCenter
                    checked: row.checked
                    enabled: false
                    opacity: 1
                    Accessible.ignored: true
                }
                contentItem: RowLayout {
                    Item { Layout.preferredWidth: 45 }
                    Label { text: row.modelData.date; Layout.preferredWidth: 150 }
                    Label { text: row.modelData.name; textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight }
                    Label { text: row.modelData.payment; Layout.preferredWidth: 90 }
                    Label { text: row.modelData.amount; Layout.preferredWidth: 80 }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Button {
                text: "Отметить оплату"
                enabled: !window.payments.busy && window.selection.length > 0
                onClicked: window.payments.mark(window.selection, true)
            }
            Button {
                text: "Снять отметку"
                enabled: !window.payments.busy && window.selection.length > 0
                onClicked: window.payments.mark(window.selection, false)
            }
            Label {
                Layout.fillWidth: true
                text: window.payments.notice || "Занятий в списке: " + list.count
                wrapMode: Text.Wrap
            }
        }
    }
    Dialog {
        id: errorDialog
        anchors.centerIn: parent
        width: 435
        modal: true
        standardButtons: Dialog.Ok
        Label { id: errorText; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText }
    }
}
