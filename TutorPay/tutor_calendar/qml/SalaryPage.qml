import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: page
    property bool chartView: false
    required property var controller
    property date month: new Date()
    property var report: ({})
    property string notice: ""
    property string expanded: ""
    property bool loading: false
    readonly property var students: report.students || []
    readonly property color teacherColor: "#225c96"
    readonly property color studentColor: "#824494"

    function money(value) {
        return Number(value).toLocaleString(Qt.locale("ru_RU"), "f", Number.isInteger(value) ? 0 : 2) + " ₽"
    }
    function hours(value) { return Number(value.toFixed(2)).toLocaleString(Qt.locale("ru_RU"), "g", 5) }
    function load(refresh = false) {
        if (!refresh) {
            expanded = ""
            report = {}
        }
        loading = true
        notice = refresh ? "Обновление из iCloud…" : "Загрузка…"
        controller.requestSalary(month.getFullYear(), month.getMonth() + 1, refresh)
    }
    function shift(delta) {
        month = new Date(month.getFullYear(), month.getMonth() + delta, 1)
        load()
    }
    function copyDates(lessons) {
        controller.copySalaryDates(lessons.map(row => row.date))
        notice = "Скопировано дат: " + lessons.length
    }
    onVisibleChanged: if (visible && controller) load()
    Connections {
        target: page.controller
        function onSalaryReady(year, m, data, error) {
            if (year === page.month.getFullYear() && m === page.month.getMonth() + 1) {
                page.loading = false
                if (!error) page.report = data
                page.notice = error
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Label { text: page.chartView ? "Прогноз зарплаты по ученикам" : "Ведомость по ученикам"; font.pixelSize: 23; font.bold: true; Layout.fillWidth: true }
        Button { text: "‹"; Accessible.name: "Предыдущий месяц"; onClicked: page.shift(-1) }
        Label { text: Qt.locale("ru_RU").standaloneMonthName(page.month.getMonth()) + " " + page.month.getFullYear() }
        Button { text: "›"; Accessible.name: "Следующий месяц"; onClicked: page.shift(1) }
        Button { text: "Текущий месяц"; onClicked: { page.month = new Date(); page.load() } }
    }
    RowLayout {
        Layout.fillWidth: true
        Label { Layout.fillWidth: true; text: page.report.savedAt ? "Ведомость сохранена " + page.report.savedAt + " МСК" : "" }
        Button { text: "Обновить месяц из iCloud"; enabled: !page.loading; onClicked: page.load(true) }
    }
    RowLayout {
        visible: page.students.length > 0
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: "Начислено  " + page.money(page.report.earned || 0) + "     Прогноз  " + page.money((page.report.earned || 0) + (page.report.expected || 0))
            font.weight: Font.DemiBold
        }
    }
    Label {
        visible: text.length > 0
        text: [page.notice, page.report.missing ? "Без цены: " + page.report.missing : ""].filter(Boolean).join("   ·   ")
    }
    Label { visible: page.report.students !== undefined && !page.students.length; text: "За этот месяц занятий нет" }

    ListView {
        id: forecast
        visible: page.chartView && count > 0
        Layout.fillWidth: true
        Layout.fillHeight: true
        orientation: ListView.Horizontal
        clip: true
        model: page.students
        readonly property real maximum: page.students.reduce((largest, student) => Math.max(largest, student.total), 0)
        ScrollBar.horizontal: ScrollBar { policy: forecast.contentWidth > forecast.width ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
        delegate: Item {
            id: column
            required property var modelData
            width: Math.max(116, Math.min(180, forecast.width / Math.max(1, forecast.count)))
            height: forecast.height - 12
            readonly property real plotHeight: Math.max(0, height - nameLabel.height - amountLabel.implicitHeight - 6)
            Rectangle {
                id: bar
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: nameLabel.top
                width: parent.width * 0.52
                height: forecast.maximum > 0 ? column.plotHeight * column.modelData.total / forecast.maximum : 0
                color: "#3869a0"
            }
            Label {
                id: amountLabel
                anchors.horizontalCenter: bar.horizontalCenter
                anchors.bottom: bar.top
                text: page.money(column.modelData.total)
            }
            Label {
                id: nameLabel
                anchors.bottom: parent.bottom
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                padding: 3
                elide: Text.ElideRight
                text: column.modelData.name
                ToolTip.visible: nameHover.hovered && truncated
                ToolTip.text: text
                HoverHandler { id: nameHover }
            }
        }
    }

    component TableLine: RowLayout {
        property var student: null
        property bool summary: false
        spacing: 4
        Label {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: parent.summary ? "Итог" : parent.student ? (page.expanded === parent.student.name ? "▾  " : "▸  ") + parent.student.name : "Ученик"
            elide: Text.ElideRight
            font.bold: true
        }
        Label { Layout.preferredWidth: 92; wrapMode: Text.WordWrap; text: parent.student ? parent.student.held : "Проведено уроков" }
        Label { Layout.preferredWidth: 85; wrapMode: Text.WordWrap; text: parent.student ? page.hours(parent.student.hours) : "Проведено часов" }
        Label { Layout.preferredWidth: 64; wrapMode: Text.WordWrap; text: parent.student ? parent.student.lessonCount : "Всего уроков" }
        Label { Layout.preferredWidth: 64; wrapMode: Text.WordWrap; text: parent.student ? page.hours(parent.student.totalHours) : "Всего часов" }
        Label {
            Layout.preferredWidth: 85
            horizontalAlignment: Text.AlignRight
            wrapMode: Text.WordWrap
            text: !parent.student ? "Ставка в час" : parent.student.rate == null ? "—" : page.money(parent.student.rate)
        }
        Label { Layout.preferredWidth: 94; horizontalAlignment: Text.AlignRight; text: parent.student ? page.money(parent.student.earned) : "Начислено" }
        Label { Layout.preferredWidth: 94; horizontalAlignment: Text.AlignRight; text: parent.student ? page.money(parent.student.total) : "Прогноз" }
    }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: 48
        visible: !page.chartView && page.students.length > 0
        color: "#e3ebf4"
        TableLine { anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12 }
    }
    ListView {
        id: list
        visible: !page.chartView
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        model: page.students
        ScrollBar.vertical: ScrollBar {}
        delegate: Column {
            id: row
            required property var modelData
            required property int index
            width: list.width
            function count(kind, delta) {
                return page.controller.transferCount(page.month.getFullYear(), page.month.getMonth()+1, modelData.name, kind, delta)
            }
            property int teacherMoves: count("teacher", 0)
            property int studentMoves: count("student", 0)
            ItemDelegate {
                width: parent.width
                leftPadding: 12; rightPadding: 12
                Accessible.name: row.modelData.name
                background: Rectangle { color: page.expanded === row.modelData.name ? "#dfebfa" : row.index % 2 ? "#f4f7fa" : "white" }
                contentItem: TableLine { student: row.modelData }
                onClicked: page.expanded = page.expanded === row.modelData.name ? "" : row.modelData.name
            }
            Loader {
                visible: active
                height: active && item ? item.implicitHeight : 0
                width: parent.width
                active: page.expanded === row.modelData.name
                sourceComponent: ColumnLayout {
                    spacing: 4
                    Label {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        text: "Всего занятий: " + row.modelData.lessons.length + "     Отмены: " + row.modelData.cancelled
                              + "     Платные отмены: " + row.modelData.paidCancelled + "     Ожидается: " + page.money(row.modelData.expected)
                    }
                    RowLayout {
                        Repeater {
                            model: ["teacher", "student"]
                            delegate: RowLayout {
                                id: counter
                                required property string modelData
                                readonly property bool teacher: modelData === "teacher"
                                readonly property int value: teacher ? row.teacherMoves : row.studentMoves
                                function change(delta) {
                                    const n = row.count(modelData, delta)
                                    if (n >= 0) {
                                        if (teacher) row.teacherMoves = n
                                        else row.studentMoves = n
                                    }
                                }
                                Label { text: counter.teacher ? "Мои переносы" : "Переносы ученика"; color: counter.teacher ? page.teacherColor : page.studentColor }
                                ToolButton { text: "−"; enabled: counter.value > 0; onClicked: counter.change(-1) }
                                Label { text: counter.value }
                                ToolButton { text: "+"; onClicked: counter.change(1) }
                            }
                        }
                    }
                    Button { text: "Скопировать даты ученика"; onClicked: page.copyDates(row.modelData.lessons) }
                    Repeater {
                        model: row.modelData.lessons
                        delegate: Label {
                            required property var modelData
                            Layout.fillWidth: true
                            padding: 5
                            text: modelData.date + "   " + modelData.time + "     " + modelData.minutes + " мин     " + modelData.status
                                  + "     " + (modelData.amount == null ? "Цена не указана" : page.money(modelData.amount))
                        }
                    }
                }
            }
        }
    }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: 40
        visible: !page.chartView && !!page.report.totals
        color: "#e3ebf4"
        TableLine {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            summary: true
            student: page.report.totals || null
        }
    }
}
