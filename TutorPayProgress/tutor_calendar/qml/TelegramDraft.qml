import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property var controller
    property var lesson: ({})
    anchors.centerIn: parent
    width: Math.min(570, parent.width - 36)
    height: Math.min(460, parent.height - 24)
    modal: true
    title: "Telegram · " + (lesson.student || "")
    function openFor(item) {
        lesson = item
        editor.clear()
        open()
        editor.forceActiveFocus()
    }
    function appendLine(line) {
        editor.insert(editor.length, (editor.length ? "\n" : "") + line)
        editor.forceActiveFocus()
    }
    contentItem: ColumnLayout {
        Label {
            Layout.fillWidth: true
            text: dialog.lesson.telegram || ""
            elide: Text.ElideMiddle
            textFormat: Text.PlainText
        }
        RowLayout {
            Button {
                text: "Напоминание"
                onClicked: dialog.appendLine("Привет! Напоминаю о занятии " + dialog.lesson.date
                                             + " в " + dialog.lesson.time.slice(0, 5) + ".")
            }
            Button {
                text: "Телемост"
                enabled: !!dialog.lesson.call
                onClicked: dialog.appendLine("Ссылка на занятие: " + dialog.lesson.call)
            }
            Button {
                text: "Доска"
                enabled: !!dialog.lesson.board
                onClicked: dialog.appendLine("Доска: " + dialog.lesson.board)
            }
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            TextArea {
                id: editor
                objectName: "telegramText"
                placeholderText: "Напишите сообщение или выберите шаблон"
                wrapMode: TextEdit.Wrap
                selectByMouse: true
                textFormat: TextEdit.PlainText
            }
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: "Для закрытых групп и длинных сообщений текст копируется в буфер. Вставьте его через Ctrl+V. Отправку подтвердите в Telegram."
        }
        RowLayout {
            Button { text: "Отмена"; onClicked: dialog.close() }
            Item { Layout.fillWidth: true }
            Button {
                highlighted: true
                objectName: "openTelegramDraft"
                text: editor.text.trim() ? "Подготовить сообщение" : "Открыть чат"
                onClicked: {
                    if (dialog.controller.openTelegram(dialog.lesson.key, dialog.lesson.telegram, editor.text, false))
                        dialog.close()
                }
            }
        }
    }
}
