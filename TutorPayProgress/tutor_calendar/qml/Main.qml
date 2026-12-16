import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts
import QtCore

ApplicationWindow {
    id: window
    required property var calendar
    AssistantWindow { id: assistantWindow; agent: window.calendar.assistant }
    HomeworkPreview { id: homeworkPreview; controller: window.calendar }
    TelegramDraft { id: telegramDraft; controller: window.calendar }
    SchoolHours { id: schoolHours; controller: window.calendar }
    FrameSizeDialog { id: frameSizeDialog; controller: window.calendar }
    property string section: "calendar"
    property string selectedKey: ""
    readonly property var selectedLesson: calendar.state.lessons.find(lesson => lesson.key === selectedKey) || null
    function launch(l) {
        if (l.call || l.board) calendar.startLesson(l.key, l.call, l.board)
        else roomDialog.openFor(l)
    }
    function chat(l) {
        if (l.telegram) calendar.openTelegram(l.key, l.telegram, "", false)
        else roomDialog.openFor(l)
    }
    property bool closeApproved: false
    visible: true
    width: 1320
    height: 800
    minimumWidth: 900
    minimumHeight: 480
    title: "TutorPay Progress · Кабинет репетитора"
    color: "#f3f6fa"
    Material.accent: "#275caa"
    Material.theme: Material.Light
    font.family: "Segoe UI"
    Component.onCompleted: calendar.load_schedule()

    Settings {
        category: "quickWindow"
        property alias width: window.width
        property alias height: window.height
    }

    onClosing: close => {
        if (calendar.pngState.sending) { close.accepted = false; return }
        if (closeApproved || (!calendar.saving && !calendar.pendingCount)) {
            assistantWindow.close()
            return
        } else {
            close.accepted = false
            if (!calendar.saving)
                closeDialog.open()
        }
    }
    Connections {
        target: calendar
        function onError(title, message) {
            errorDialog.title = title
            errorMessage.text = message
            errorDialog.open()
        }
        function onCloseReady() { window.close() }
        function onPreviewReady(key) {
            if (window.selectedKey === key) homeworkPreview.open()
        }
        function onHomeworkSent() { homeworkPreview.close() }
        function onSummaryReady(key, value) {
            if (window.selectedKey !== key) {
                return
            }
            summaryText.text = value
            summaryText.cursorPosition = 0
            summaryDialog.open()
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 20
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Button { text: "Календарь"; highlighted: window.section === "calendar"; onClicked: window.section = "calendar" }
            Button { text: window.width < 1100 ? "Прогресс" : "Прогресс учеников"; highlighted: window.section === "progress"; onClicked: window.section = "progress" }
            Button { text: (window.width<1100 ? "₽ (" : "Поступления (") + calendar.incomeList.length + ")"; onClicked: incomeDialog.open() }
            Button { text: "Зарплата"; highlighted: window.section === "salary"; onClicked: window.section = "salary" }
            Button { text: "Диаграмма"; highlighted: window.section === "chart"; onClicked: window.section = "chart" }
            Button { text: "AI-помощник"; onClicked: assistantWindow.launch() }
            Item { Layout.fillWidth: true }
            Button { text: window.width<1100 ? "Excel" : "Открыть Excel"; onClicked: calendar.open_excel() }
            Button {
                text: window.width < 1100 ? "⚙" : "⚙  Настройки"
                onClicked: settingsMenu.open()
                Menu {
                    id: settingsMenu
                    MenuItem {
                        text: "Размеры фреймов Holst"
                        onTriggered: frameSizeDialog.open()
                    }
                    MenuItem {
                        text: "Сверка часов"
                        onTriggered: schoolHours.open()
                    }
                    MenuItem {
                        text: "Банк заданий ЕГЭ"
                        onTriggered: calendar.openEgeBank()
                    }
                    MenuItem {
                        text: "Подключить iCloud"
                        enabled: !calendar.loading && !calendar.saving && !calendar.pendingCount
                        onTriggered: {
                            email.text = calendar.accountEmail()
                            accountPassword.clear()
                            accountDialog.open()
                        }
                    }
                }
            }
        }
        ProgressPage {
            visible: window.section === "progress"
            backend: window.calendar.progress
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
        SalaryPage {
            visible: window.section === "salary" || window.section === "chart"
            chartView: window.section === "chart"
            controller: window.calendar
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
        RowLayout {
            visible: window.section === "calendar"
            Layout.fillWidth: true
            Button {
                text: "‹"; Accessible.name: "Предыдущая неделя"
                enabled: (calendar.state.period && calendar.canNavigate(-7)); onClicked: calendar.navigate(-7)
            }
            Button { text: "Сегодня"; enabled: (calendar.state.period && calendar.canNavigate(0)); onClicked: calendar.navigate(0) }
            Button {
                text: "›"; Accessible.name: "Следующая неделя"
                enabled: (calendar.state.period && calendar.canNavigate(7)); onClicked: calendar.navigate(7)
            }
            Label {
                text: (calendar.appearance === "journal" ? calendar.state.period.replace(/\.\d{4}$/, "") : calendar.state.period) + " · МСК"
                Layout.fillWidth: true
                font.weight: Font.DemiBold
            }
            Button { text: "Неделя"; highlighted: calendar.appearance === "week"; onClicked: calendar.setAppearance("week") }
            Button { text: "Журнал"; highlighted: calendar.appearance === "journal"; onClicked: calendar.setAppearance("journal") }
        }
        RowLayout {
            visible: window.section === "calendar"
            Layout.fillWidth: true
            Button {
                text: calendar.loading ? "Загрузка…" : "Обновить из iCloud"
                enabled: !calendar.loading && !calendar.saving
                onClicked: calendar.load_schedule()
            }
            Item { Layout.fillWidth: true }
            Button {
                visible: calendar.pendingCount > 0
                text: "Список изменений"
                onClicked: pendingDialog.open()
            }
            Button {
                visible: calendar.pendingCount > 0
                text: "Сохранить статусы в iCloud (" + calendar.pendingCount + ")"
                highlighted: true
                enabled: !calendar.loading && !calendar.saving
                onClicked: calendar.saveStatuses()
            }
        }
        Item {
            id: workspace
            readonly property bool compact: width < 1040
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: window.section === "calendar"
            Loader {
                anchors.fill: parent
                anchors.rightMargin: details.visible && !workspace.compact ? details.width + 12 : 0
                sourceComponent: calendar.appearance === "week" ? weekView : journalView
            }
            Rectangle {
                id: details
                visible: window.selectedLesson !== null
                anchors.right: parent.right
                width: workspace.compact ? 320 : 292
                height: parent.height
                MouseArea { anchors.fill: parent }
                Shortcut { sequence: "Escape"; enabled: details.visible && workspace.visible; onActivated: window.selectedKey = "" }
                radius: 12
                color: "white"
                border.color: "#dfe7ef"
                ScrollView {
                    id: detailScroll
                    anchors.fill: parent
                    anchors.margins: 14
                    contentWidth: availableWidth
                    ColumnLayout {
                        width: detailScroll.availableWidth
                        spacing: 8
                        readonly property var lesson: window.selectedLesson
                        RowLayout {
                            Layout.fillWidth: true
                            Label {
                                Layout.fillWidth: true
                                text: parent.parent.lesson ? parent.parent.lesson.date + " · " + parent.parent.lesson.time : ""
                                color: "#516579"
                            }
                            ToolButton { text: "×"; Accessible.name: "Закрыть детали"; onClicked: window.selectedKey = "" }
                        }
                        Label {
                            Layout.fillWidth: true
                            text: parent.lesson ? parent.lesson.title : ""
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            font.pixelSize: 19
                            font.weight: Font.DemiBold
                        }
                        Button {
                            Layout.fillWidth: true
                            visible: !!parent.lesson
                            highlighted: true
                            text: "Начать урок"
                            objectName: "launchLesson"
                            background: Rectangle { radius: 8; color: parent.down ? "#184889" : "#275caa" }
                            palette.buttonText: "white"
                            onClicked: window.launch(window.selectedLesson)
                        }
                        RowLayout {
                            Button { leftPadding: 6; rightPadding: 6; text: "Ссылки"; onClicked: roomDialog.openFor(window.selectedLesson) }
                            Button {
                                leftPadding: 6; rightPadding: 6; text: "Telegram"
                                onClicked: {
                                    const lesson = window.selectedLesson
                                    if (lesson.telegram) telegramDraft.openFor(lesson)
                                    else roomDialog.openFor(lesson)
                                }
                            }
                            CheckBox {
                                text: "ДЗ"
                                checked: !!window.selectedLesson && window.selectedLesson.given
                                onClicked: calendar.setHomework(window.selectedKey, checked)
                            }
                        }
                        Button {
                            objectName: "copyHomework"
                            Layout.fillWidth: true
                            visible: !!parent.lesson && !!parent.lesson.board && calendar.hasHolst(parent.lesson.key)
                            enabled: !calendar.pngState.busy && !calendar.holstJobs[window.selectedKey]
                            text: calendar.pngState.busy && calendar.pngState.key === window.selectedKey
                                  ? "Собираю ДЗ…" : "Предпросмотр ДЗ"
                            onClicked: calendar.copyHomework(window.selectedKey, -1)
                        }
                        Button {
                            objectName: "lessonSummary"
                            background: Rectangle {
                                radius: 8
                                color: parent.down ? "#d9e7fc" : "#eef4fe"
                                border.color: "#c5dafa"
                            }
                            Layout.fillWidth: true
                            visible: !!parent.lesson && !!parent.lesson.board && calendar.hasHolst(parent.lesson.key)
                            enabled: !calendar.holstJobs[window.selectedKey]
                            text: calendar.holstJobs[window.selectedKey] || "Сводка по занятию"
                            onClicked: calendar.requestSummary(window.selectedKey, false)
                            ToolTip.visible: hovered
                            ToolTip.text: "Codex получит снимки работы и ДЗ этого занятия. Заметки не изменятся."
                        }
                        Label { text: "Статус занятия" }
                        ComboBox {
                            id: statusPicker
                            Layout.fillWidth: true
                            model: parent.lesson ? parent.lesson.statuses : []
                            currentIndex: parent.lesson ? model.indexOf(parent.lesson.status) : -1
                            enabled: !calendar.saving
                            onActivated: calendar.setStatus(window.selectedKey, currentText)
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: text.length > 0
                            wrapMode: Text.Wrap
                            text: !parent.lesson ? "" : parent.lesson.pending ? "Ожидает сохранения в iCloud"
                                : !parent.lesson.hasStatus ? "В календаре нет отметки" : ""
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: text.length > 0
                            wrapMode: Text.Wrap
                            text: parent.lesson && parent.lesson.historical ? "Прежняя отметка: " + parent.lesson.historical : ""
                        }
                        Label { text: "Заметка" }
                        TextArea {
                            id: noteEditor
                            Layout.fillWidth: true
                            placeholderText: "Заметка по занятию"
                            textFormat: TextEdit.PlainText
                            wrapMode: TextEdit.Wrap
                            text: window.selectedLesson ? window.selectedLesson.note : ""
                            onTextChanged: {
                                const lesson = window.selectedLesson
                                if (activeFocus && lesson && text !== lesson.note)
                                    calendar.saveNote(lesson.key, text)
                            }
                        }
                        Label {
                            visible: !!parent.lesson
                            text: noteEditor.text !== (parent.lesson?.note || "") ? "Не сохранено" :
                                  noteEditor.text.length ? "Сохранено на компьютере" : "Сохраняется на компьютере"
                            color: "#516579"
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: parent.lesson ? parent.lesson.avito || parent.lesson.future : false
                            text: visible ? [parent.lesson.future ? "Предстоит" : "", parent.lesson.payment, parent.lesson.amount].filter(Boolean).join(" · ") : ""
                            color: !parent.lesson || parent.lesson.future ? "#687480" : parent.lesson.paid ? "#217044" : "#ad3636"
                        }
                        Button {
                            Layout.fillWidth: true
                            visible: parent.lesson ? parent.lesson.avito : false
                            Material.background: !parent.lesson || parent.lesson.future ? "#e5e8ec" : parent.lesson.paid ? "#c9ead7" : "#f5d2d2"
                            text: visible && parent.lesson.paid ? "Снять отметку оплаты" : "Отметить оплату"
                            enabled: !calendar.saving
                            onClicked: calendar.togglePayment(window.selectedKey)
                        }
                        Button {
                            Layout.fillWidth: true
                            visible: parent.lesson ? parent.lesson.mefodiy : false
                            id: reportButton
                            objectName: "lessonReportButton"
                            text: visible && parent.lesson.reported ? "Отчёт заполнен" : "Отчёт Мефодий"
                            onClicked: {
                                if (window.selectedLesson.reported) {
                                    reportMenu.lessonKey = window.selectedKey
                                    reportMenu.popup(0, reportButton.height)
                                } else reportDialog.openFor(window.selectedKey)
                            }
                            Menu {
                                id: reportMenu
                                property string lessonKey
                                MenuItem {
                                    objectName: "viewSavedReport"
                                    text: "Посмотреть отчёт"
                                    onTriggered: {
                                        savedAnswers.text = calendar.reportText(reportMenu.lessonKey)
                                        savedReport.open()
                                    }
                                }
                                MenuItem {
                                    text: "Заполнить повторно"
                                    onTriggered: reportDialog.openFor(reportMenu.lessonKey)
                                }
                                MenuItem {
                                    text: "Убрать отметку о заполнении"
                                    onTriggered: calendar.unmarkReport(reportMenu.lessonKey)
                                }
                            }
                        }

                    }
                }
            }
        }
        Label {
            Layout.fillWidth: true
            visible: window.section === "calendar"
            text: calendar.notice
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: "#516579"
        }
    }

    IncomeDialog { id: incomeDialog; controller: window.calendar }
    Dialog {
        id: pendingDialog
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        width: 480
        title: "Ожидают сохранения в iCloud"
        standardButtons: Dialog.Close
        contentItem: ListView {
            implicitHeight: Math.min(300, contentHeight)
            clip: true
            model: calendar.pendingDescriptions
            delegate: ItemDelegate { required property string modelData; width: ListView.view.width; text: modelData }
            ScrollBar.vertical: ScrollBar {}
        }
    }

    Component {
        id: weekView
        WeekView {
            calendar: window.calendar
            onRequestCall: lesson => window.launch(lesson)
            onRequestChat: lesson => window.chat(lesson)
            stateData: calendar.state
            selectedKey: window.selectedKey
            onSelected: key => window.selectedKey = key
        }
    }
    Component {
        id: journalView
        JournalView {
            entries: calendar.state.lessons
            selectedKey: window.selectedKey
            onSelected: key => window.selectedKey = key
        }
    }
    Dialog {
        id: summaryDialog
        objectName: "summaryDialog"
        background: Rectangle { color: "white"; radius: 18 }
        anchors.centerIn: parent
        width: Math.min(640, window.width - 48)
        height: Math.min(560, window.height - 48)
        modal: true
        title: "Сводка по занятию"
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: window.selectedLesson ? window.selectedLesson.title + " · " + window.selectedLesson.date + " · " + window.selectedLesson.time : ""
                elide: Text.ElideRight
                textFormat: Text.PlainText
                font.bold: true
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth
                TextArea {
                    id: summaryText
                    objectName: "summaryText"
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    readOnly: true
                    selectByMouse: true
                }
            }
            Label { text: "Сводка сохранена на компьютере"; color: "#516579" }
            RowLayout {
                Button {
                    text: "Обновить по фреймам"
                    onClicked: {
                        summaryDialog.close()
                        calendar.requestSummary(window.selectedKey, true)
                    }
                }
                Button {
                    text: "Копировать"
                    onClicked: { summaryText.selectAll(); summaryText.copy(); summaryText.deselect() }
                }
                Item { Layout.fillWidth: true }
                Button { text: "Закрыть"; onClicked: summaryDialog.close() }
            }
        }
    }
    Dialog {
        id: errorDialog
        anchors.centerIn: parent
        width: 460
        modal: true
        z: 10
        standardButtons: Dialog.Ok
        Label { id: errorMessage; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.PlainText }
    }
    Dialog {
        id: accountDialog
        anchors.centerIn: parent
        width: 400
        title: "Подключить iCloud"
        modal: true
        onClosed: accountPassword.clear()
        ColumnLayout {
            anchors.fill: parent
            TextField { id: email; Layout.fillWidth: true; placeholderText: "Почта Apple Account" }
            TextField { id: accountPassword; Layout.fillWidth: true; placeholderText: "Пароль приложения"; echoMode: TextInput.Password }
            RowLayout {
                Button { text: "Отмена"; onClicked: accountDialog.close() }
                Button {
                    text: "Подключить"; highlighted: true
                    onClicked: { if (calendar.connectAccount(email.text, accountPassword.text)) accountDialog.close() }
                }
            }
        }
    }
    Dialog {
        id: savedReport
        objectName: "savedReport"
        onAboutToShow: answersScroll.contentY = 0
        anchors.centerIn: parent
        width: Math.min(500, window.width - 40)
        title: "Заполненный отчёт"
        modal: true
        standardButtons: Dialog.Close
        contentItem: Flickable {
            id: answersScroll
            objectName: "savedReportScroll"
            implicitHeight: Math.min(savedAnswers.implicitHeight, Math.max(100, window.height - 180))
            contentWidth: width
            contentHeight: savedAnswers.height
            flickableDirection: Flickable.VerticalFlick
            clip: true
            ScrollBar.vertical: ScrollBar {}
            Label {
                id: savedAnswers
                objectName: "savedReportAnswers"
                width: Math.max(0, answersScroll.width - 12)
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
            }
        }
    }
    Dialog {
        id: roomDialog
        property string lessonKey
        function openFor(lesson) {
            lessonKey = lesson.key
            roomName.text = lesson.title
            roomUrl.text = lesson.call
            boardUrl.text = lesson.board
            telegramUrl.text = lesson.telegram
            const index = window.calendar.rooms.findIndex(room => room.url === lesson.call)
            roomPicker.currentIndex = index < 0 ? roomPicker.count - 1 : index
            open()
        }
        anchors.centerIn: parent
        width: 430
        title: "Ссылки ученика"
        modal: true
        ColumnLayout {
            anchors.fill: parent
            Label { text: "Телемост" }
            ComboBox {
                id: roomPicker
                Layout.fillWidth: true
                textRole: "label"
                valueRole: "url"
                model: window.calendar.rooms.concat([{label: "Ввести ссылку вручную", url: ""}])
            }
            TextField { id: roomName; Layout.fillWidth: true; visible: !roomPicker.currentValue; placeholderText: "Название" }
            TextField { id: roomUrl; Layout.fillWidth: true; visible: !roomPicker.currentValue; placeholderText: "https://…" }
            Label { text: "Доска Холст" }
            TextField { id: boardUrl; Layout.fillWidth: true; placeholderText: "https://…" }
            Label { text: "Telegram · личный чат или группа" }
            TextField { id: telegramUrl; Layout.fillWidth: true; placeholderText: "@username или https://t.me/…" }
            RowLayout {
                Button { text: "Отмена"; onClicked: roomDialog.close() }
                Button {
                    text: "Сохранить"; highlighted: true
                    onClicked: {
                        const url = roomPicker.currentValue
                        if (calendar.bindRoom(roomDialog.lessonKey, url ? roomPicker.currentText : roomName.text, url || roomUrl.text, boardUrl.text, telegramUrl.text))
                            roomDialog.close()
                    }
                }
            }
        }
    }
    ReportDialog { id: reportDialog; calendar: window.calendar }
    Dialog {
        id: closeDialog
        anchors.centerIn: parent
        title: "Несохранённые изменения"
        modal: true
        ColumnLayout {
            Label { text: "Сохранить статусы занятий в iCloud перед закрытием?" }
            RowLayout {
                Button { text: "Не закрывать"; onClicked: closeDialog.close() }
                Button {
                    text: "Не сохранять"
                    onClicked: {
                        window.closeApproved = true
                        calendar.discardStatuses()
                        window.close()
                    }
                }
                Button {
                    text: "Сохранить"; highlighted: true
                    enabled: !calendar.loading
                    onClicked: { closeDialog.close(); calendar.saveAndClose() }
                }
            }
        }
    }
}
