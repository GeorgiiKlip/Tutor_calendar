import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property var controller
    property string errorMessage
    readonly property var numberLocale: Qt.locale()
    readonly property var dimensions: [lessonWidth, lessonHeight, homeworkWidth, homeworkHeight]

    title: "Размеры фреймов Holst"
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: 530
    modal: true

    function save() {
        const values = {}
        for (const field of dimensions) {
            if (field.text.trim()) {
                if (!field.acceptableInput) {
                    field.forceActiveFocus()
                    errorMessage = "Минимальное значение для выделенного поля — " + field.minimum + "."
                    return
                }
                values[field.dimension] = Number.fromLocaleString(numberLocale, field.text.trim())
            }
        }
        errorMessage = controller.saveFrameSizes(values)
        if (!errorMessage)
            accept()
    }

    onAboutToShow: {
        const settings = controller.frameSizeSettings()
        errorMessage = ""
        for (const field of dimensions) {
            const key = field.dimension
            field.minimum = settings.minimums[key]
            field.placeholderText = Number(settings.defaults[key]).toLocaleString(numberLocale, "f", 2)
            field.text = settings.saved[key] === undefined ? "" : String(settings.saved[key]).replace(".", numberLocale.decimalPoint)
        }
    }

    component DimensionField: TextField {
        id: field
        required property string dimension
        property real minimum
        objectName: dimension
        Layout.fillWidth: true
        implicitWidth: 105
        selectByMouse: true
        inputMethodHints: Qt.ImhFormattedNumbersOnly
        validator: DoubleValidator {
            bottom: field.minimum
            locale: dialog.numberLocale.name
            notation: DoubleValidator.StandardNotation
        }
        onAccepted: dialog.save()
    }

    contentItem: ColumnLayout {
        spacing: 10
        GridLayout {
            Layout.fillWidth: true
            columns: 3
            columnSpacing: 12
            Item {}
            Label { text: "Ширина" }
            Label { text: "Высота" }
            Label { text: "Классная работа" }
            DimensionField { id: lessonWidth; dimension: "lessonWidth"; Accessible.name: "Ширина классной работы" }
            DimensionField { id: lessonHeight; dimension: "lessonHeight"; Accessible.name: "Высота классной работы" }
            Label { text: "Домашнее задание" }
            DimensionField { id: homeworkWidth; dimension: "homeworkWidth"; Accessible.name: "Ширина домашнего задания" }
            DimensionField { id: homeworkHeight; dimension: "homeworkHeight"; Accessible.name: "Высота домашнего задания" }
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: "Размеры применяются к новым фреймам. Пустое поле оставляет стандартный размер."
        }
        Label {
            Layout.fillWidth: true
            visible: !!dialog.errorMessage
            wrapMode: Text.Wrap
            color: "#a32929"
            text: dialog.errorMessage
        }
    }

    footer: DialogButtonBox {
        Button {
            text: "По умолчанию"
            DialogButtonBox.buttonRole: DialogButtonBox.ResetRole
            onClicked: {
                for (const field of dialog.dimensions)
                    field.clear()
                dialog.errorMessage = ""
            }
        }
        Button {
            text: "Отмена"
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            onClicked: dialog.reject()
        }
        Button {
            objectName: "saveFrameSizes"
            text: "Сохранить"
            highlighted: true
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: dialog.save()
        }
    }
}
