import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: preview
    objectName: "homeworkPreview"
    required property var controller
    readonly property var info: controller.pngState
    anchors.centerIn: parent
    width: Math.min(880, parent.width - 36)
    height: parent.height - 36
    modal: true
    closePolicy: info.sending ? Popup.NoAutoClose : Popup.CloseOnEscape
    title: "Домашнее задание · " + (info.student || "")
    onAboutToShow: {
        list.positionViewAtBeginning()
        chatTitle.text = info.chatTitle || ""
        api.checked = false
    }
    contentItem: ColumnLayout {
        spacing: 8
        TextField {
            id: chatTitle
            objectName: "telegramChatTitle"
            visible: !api.checked && !!preview.info.url
            Layout.fillWidth: true
            placeholderText: "Название чата в Telegram для автовставки"
            selectByMouse: true
        }
        Label {
            Layout.fillWidth: true
            visible: chatTitle.visible
            wrapMode: Text.Wrap
            text: "Укажите точное название чата без счётчика. Если оно не совпадёт или поле пустое, вставьте ДЗ вручную через Ctrl+V. Проверьте вложения перед отправкой."
        }
        Label {
            Layout.fillWidth: true
            textFormat: Text.PlainText
            text: (preview.info.url || "Telegram не указан") + "   ·   PNG: " + (preview.info.count || 0)
            elide: Text.ElideMiddle
        }
        Label {
            Layout.fillWidth: true
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            visible: api.checked
            color: preview.info.peer ? "#165f49" : "#805426"
            text: preview.info.sending ? "Отправляю…" : preview.info.working ? "Проверяю получателя…"
                  : preview.info.message || ""
        }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 16
            model: preview.info.images || []
            ScrollBar.vertical: ScrollBar {}
            delegate: Column {
                required property string modelData
                required property int index
                width: list.width - 16
                Button {
                    text: "Скопировать PNG " + (index + 1)
                    onClicked: preview.controller.copyHomework(preview.info.key, index)
                }
                Image {
                    objectName: "homeworkPage"
                    width: parent.width
                    height: implicitWidth ? width * implicitHeight / implicitWidth : 0
                    source: "data:image/png;base64," + modelData
                    cache: false
                    mipmap: true
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Button {
                text: "Отмена"
                enabled: !preview.info.sending
                onClicked: preview.close()
            }
            CheckBox {
                id: api
                text: "Telethon"
                enabled: !preview.info.working && !!preview.info.url
                onClicked: if (checked) preview.controller.homeworkTelegram(false)
            }
            Button {
                text: "Войти в Telegram"
                visible: api.checked && !!preview.info.login
                onClicked: preview.controller.loginTelegram()
            }
            Button {
                text: "Обновить"
                visible: api.checked && !preview.info.peer && !preview.info.working && !!preview.info.url
                onClicked: preview.controller.homeworkTelegram(false)
            }
            Item { Layout.fillWidth: true }
            Button {
                objectName: "desktopHomework"
                visible: !api.checked
                highlighted: true
                text: chatTitle.text.trim() ? "Вставить ДЗ в Telegram" : "Скопировать ДЗ и открыть чат"
                enabled: !!preview.info.url && !!preview.info.count && !preview.info.working
                onClicked: {
                    if (preview.controller.openTelegram(preview.info.key, preview.info.url, chatTitle.text, true))
                        preview.close()
                }
            }
            Button {
                objectName: "sendHomework"
                visible: api.checked
                highlighted: true
                text: "Отправить в Telegram"
                enabled: !!preview.info.peer && !preview.info.working && !preview.info.sent
                onClicked: preview.controller.homeworkTelegram(true)
            }
        }
    }
}
