import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: report
    required property var calendar
    property string lessonKey
    property var defaults: ({})
    anchors.centerIn: parent
    width: Math.min(480, parent.width - 24)
    title: "Отчёт о занятии"
    modal: true
    onOpened: topic.forceActiveFocus()
    function openFor(key) {
        lessonKey = key
        defaults = calendar.reportDefaults(key)
        teacher.text = defaults.teacher
        student.text = defaults.student
        subject.currentIndex = 0
        duration.currentIndex = defaults.durationIndex
        status.currentIndex = 0
        late.currentIndex = 0
        homework.currentIndex = 0
        school.currentIndex = 0
        topic.text = defaults.lessonTopic || ""
        chooseSchool()
        open()
    }
    function chooseSchool() {
        const schools = defaults.schools || []
        const byStudent = defaults.studentSchools || {}
        const index = schools.indexOf(byStudent[student.text.trim()])
        if (index >= 0)
            school.currentIndex = index
    }

    contentItem: Flickable {
        id: formScroll
        implicitHeight: Math.min(form.implicitHeight, Math.max(120, report.parent.height - 155))
        contentWidth: width
        contentHeight: form.height
        flickableDirection: Flickable.VerticalFlick
        clip: true
        ScrollBar.vertical: ScrollBar {}
        GridLayout {
            id: form
            objectName: "reportForm"
            width: Math.max(0, formScroll.width - 12)
            height: implicitHeight
            columns: 2
            Label { text: "Преподаватель" }
            TextField { id: teacher; Layout.fillWidth: true; Accessible.name: "Преподаватель" }
            Label { text: "Ученик" }
            TextField { id: student; Layout.fillWidth: true; Accessible.name: "Ученик"; onEditingFinished: report.chooseSchool() }
            Label { text: "Школа" }
            ComboBox { id: school; Layout.fillWidth: true; model: report.defaults.schools || [] }
            Label { text: "Предмет" }
            ComboBox { id: subject; Layout.fillWidth: true; model: report.defaults.subjects || [] }
            Label { text: "Тема" }
            TextField { id: topic; Layout.fillWidth: true; Accessible.name: "Тема"; objectName: "reportTopic" }
            Label { text: "Минут" }
            ComboBox { id: duration; Layout.fillWidth: true; model: report.defaults.durations || [] }
            Label { text: "Занятие состоялось" }
            ComboBox { id: status; Layout.fillWidth: true; model: report.defaults.statuses || [] }
            Label { text: "Опоздание" }
            ComboBox { id: late; Layout.fillWidth: true; model: report.defaults.lateness || [] }
            Label { text: "Домашняя работа" }
            ComboBox { id: homework; Layout.fillWidth: true; model: report.defaults.homework || [] }
        }
    }
    footer: DialogButtonBox {
        Button { text: "Отмена"; onClicked: report.close() }
        Button {
            objectName: "reportSubmit"
            text: "Заполнить форму в браузере"
            highlighted: true
            onClicked: {
                if (report.calendar.submitReport(report.lessonKey, {
                    teacher: teacher.text, student_name: student.text, lesson_topic: topic.text,
                    school: school.currentText, lesson_name: subject.currentText, duration: Number(duration.currentText),
                    lesson_status_index: status.currentIndex, lateness_index: late.currentIndex, homework_index: homework.currentIndex
                }))
                    report.close()
            }
        }
    }
}
