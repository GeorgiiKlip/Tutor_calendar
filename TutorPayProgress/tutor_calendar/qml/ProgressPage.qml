import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

ColumnLayout {
    id: page
    required property var backend
    readonly property var s: backend.state
    readonly property var r: s.rec || ({})
    readonly property var last: s.lessons?.[0] || ({})
    readonly property string lastStamp: (s.history?.[0]?.stamp || "") > (last.stamp || "") ? s.history[0].stamp : (last.stamp || "")
    function act(action, data) { return backend.act(action,data || {}) }
    onVisibleChanged: if (visible && backend) backend.open(s.student || "")
    spacing: 8

    component Body: Label {
        Layout.fillWidth: true
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: "#354b64"
        font.pixelSize: 15
        visible: text.length > 0
    }
    component Heading: Body { font.bold: true; color: "#183454"; font.pixelSize: 18 }
    component Card: Pane {
        Layout.fillWidth: true
        padding: 18
        background: Rectangle { radius: 14; color: "white"; border.color: "#dce6f1" }
    }
    component Sheet: Dialog {
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(920,parent.width-48)
        height: Math.min(680,parent.height-50)
        modal: true
        background: Rectangle { color: "white"; radius: 14 }
    }
    RowLayout {
        Heading { text: "Прогресс учеников" }
        ComboBox {
            Layout.preferredWidth: 280
            model: s.names || []
            currentIndex: model.indexOf(s.student)
            onActivated: { backend.open(currentText); scroll.contentItem.contentY=0; search.clear(); topic.currentIndex=0 }
        }
        Button { text: "План обучения ⚙"; enabled: !!s.student; onClicked: plan.open() }
    }
    Body { visible: !s.student; text: "Загрузите в календаре неделю с занятиями учеников." }
    ScrollView {
        id: scroll
        visible: !!s.student
        Layout.fillHeight: true
        Layout.fillWidth: true
        contentWidth: availableWidth
        clip: true
        ColumnLayout {
            width: scroll.availableWidth-14
            spacing: 12
            Card {
                background: Rectangle { radius: 12; color: "#eaf3ff"; border.color: "#bad5f6" }
                contentItem: ColumnLayout {
                    Body { text: "СЛЕДУЮЩЕЕ ЗАДАНИЕ"; color: "#225ba8"; font.bold: true; font.pixelSize: 12 }
                    RowLayout {
                        Heading { text: r.heading || ""; font.pixelSize: 22 }
                        Button {
                            text: backend.frameStatus.busy ? "Перенос в Holst…" : "Добавить фреймы на доску"
                            visible: !!r.primary
                            enabled: backend.frameStatus.available && !backend.frameStatus.busy
                            onClicked: backend.sendFrames()
                            ToolTip.visible: hovered
                            ToolTip.text: "Все фреймы этого номера → "+s.student
                        }
                        Button { text: "Открыть задание"; visible: !!r.primary; highlighted: true; background: Rectangle { radius: 8; color: "#235da5" } onClicked: task.open() }
                    }
                    Body { text: r.detail?.condition || "" }
                    Body { text: r.reason || "" }
                    Body { text: backend.frameStatus.message || ""; color: "#225ba8" }
                }
            }
            Card {
                contentItem: ColumnLayout {
                    RowLayout {
                        Heading { text: "Последнее занятие   " + lastStamp }
                        Button { text: "Сводки занятий"; enabled: !!last.key; onClicked: { lesson.currentIndex=0; editSummary.open() } }
                    }
                    Body { text: lastStamp===last.stamp && last.summary ? last.summary : "Сводки пока нет" }
                    Body { text: (s.history || []).filter(a=>a.stamp===lastStamp).map(a=>"№ "+a.n+" · "+s.grades[a.grade]).join("     ") }
                    Body { text: lastStamp===last.stamp && last.note ? "Комментарий   "+last.note : "" }
                }
            }
            Card {
                contentItem: ColumnLayout {
                    RowLayout {
                        Heading { text: "Общая сводка по ученику" }
                        Button { text: "Изменить"; onClicked: { profile.text=s.profile; profileDialog.open() } }
                    }
                    Body { text: s.profile || (s.legacy ? "" : "Добавьте наблюдения о сильных сторонах и пробелах.") }
                    Body {
                        objectName: "summaryStart"
                        text: s.rows?.length ? s.plan+"    ·    Выполнено "+s.completed+" из "+s.rows.length : "Назначьте план, чтобы увидеть задания по блокам."
                        font.bold: true
                        color: "#235da5"
                    }
                    Repeater {
                        model: s.blocks || []
                        ColumnLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.topMargin: 10
                            spacing: 6
                            RowLayout {
                                Body { text: modelData.title; font.bold: true }
                                Label { text: modelData.done+" из "+modelData.items.length; color: "#426380" }
                            }
                            GridLayout {
                                Layout.fillWidth: true
                                columns: page.width >= 1150 ? 3 : 2
                                columnSpacing: 8
                                rowSpacing: 6
                                Repeater {
                                    model: modelData.items
                                    Rectangle {
                                        id: tile
                                        required property var modelData
                                        readonly property var t: modelData
                                        readonly property bool upcoming: t.n===page.r.primary
                                        Layout.fillWidth: true
                                        Layout.preferredWidth: 1
                                        implicitHeight: tileRow.implicitHeight+18
                                        radius: 8
                                        color: upcoming ? "#edf4ff" : t.completed ? "#eff9f4" : "#f4f6f9"
                                        border.color: hit.containsMouse || upcoming ? "#4784cc" : "transparent"
                                        MouseArea {
                                            id: hit
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: bank.start(tile.t)
                                        }
                                        RowLayout {
                                            id: tileRow
                                            anchors.centerIn: parent
                                            width: parent.width-20
                                            spacing: 9
                                            Rectangle {
                                                implicitWidth: 22
                                                implicitHeight: 22
                                                radius: 11
                                                color: tile.t.completed ? "#187451" : "white"
                                                border.color: tile.t.completed ? "#187451" : "#adbdce"
                                                Label { anchors.centerIn: parent; text: tile.t.completed ? "✓" : ""; color: "white"; font.bold: true }
                                            }
                                            ColumnLayout {
                                                Layout.fillWidth: true
                                                spacing: 2
                                                Body { text: "№ "+tile.t.n+"  "+tile.t.title; font.bold: true }
                                                Body {
                                                    text: tile.t.indexed ? "Задачи   "+tile.t.solved+" из "+tile.t.indexed+"   ›" : "Нет задач в каталоге"
                                                    color: "#235da5"
                                                    font.pixelSize: 13
                                                }
                                                Body {
                                                    text: [tile.t.difficulty, tile.upcoming ? "Следующее" : tile.t.skipped ? "Пропущено" :
                                                           tile.t.status.includes("Повторить") ? "Повторить" : !tile.t.completed ? "Не изучали" : ""].filter(Boolean).join("  ·  ")
                                                    color: ["#526880","#187451","#92600c","#af3838"][tile.t.level]
                                                    font.pixelSize: 13
                                                }
                                            }
                                            ToolButton {
                                                text: "+"
                                                Accessible.name: "Добавить попытку № "+tile.t.n
                                                ToolTip.visible: hovered
                                                ToolTip.text: "Добавить попытку"
                                                onClicked: add.start(tile.t)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                    Body {
                        visible: !s.rows?.length && !!text
                        text: [1,2,3].map(g=>{
                            let seen=new Set(), items=[]
                            for(let a of (s.history || [])){
                                if(!seen.has(a.n) && a.grade===g) items.push("№ "+a.n)
                                seen.add(a.n)
                            }
                            return items.length ? s.grades[g]+ "  "+items.slice(0,8).join(", ") : ""
                        }).filter(Boolean).join("     ·     ")
                    }
                }
            }
            RowLayout {
                Repeater {
                    model: ["Занятий","Попыток","Легко","Средне","Сложно"]
                    Card {
                        required property int index
                        required property string modelData
                        Layout.preferredWidth: 100
                        contentItem: Heading { text: modelData+"   "+([s.total,s.history?.length,s.counts?.[1],s.counts?.[2],s.counts?.[3]][index] || 0); color: ["#234567","#234567","#167557","#986515","#bd4141"][index] }
                    }
                }
            }
            Card {
                contentItem: ColumnLayout {
                    RowLayout {
                        Heading { text: "История выполненных заданий" }
                        Button { text: "+ Попытка"; onClicked: add.start({}) }
                    }
                    RowLayout {
                        TextField { id: search; Layout.fillWidth: true; placeholderText: "Поиск по номеру или названию" }
                        ComboBox { id: topic; Layout.preferredWidth: 180; model: ["Все темы"].concat(s.topics || []) }
                        ComboBox { id: grade; model: ["Сложность"].concat(s.grades || []) }
                        ComboBox { id: period; model: ["Всё время","7 дней","30 дней","90 дней"] }
                    }
                    Repeater {
                        model: (s.history || []).filter(a=>
                            (!topic.currentIndex || a.topic===topic.currentText) &&
                            (!grade.currentIndex || a.grade===grade.currentIndex-1) &&
                            (!period.currentIndex || a.age<parseInt(period.currentText)) &&
                            (a.n+" "+a.title).toLowerCase().includes(search.text.toLowerCase()))
                        RowLayout {
                            required property var modelData
                            Label { text: modelData.stamp }
                            Body { text: "№ "+modelData.n+"  "+modelData.title }
                            Body { text: modelData.topic || "—" }
                            ComboBox { model: s.grades; currentIndex: modelData.grade; onActivated: act("grade",{id:modelData.id,grade:currentIndex}) }
                            Button { text: "Удалить"; onClicked: act("grade",{id:modelData.id,grade:-1}) }
                        }
                    }
                }
            }
            Card {
                contentItem: ColumnLayout {
                    spacing: 9
                    Heading { text: "Что повторить" }
                    Body { text: r.review || "" }
                    Heading { text: "Рекомендуемый план занятия" }
                    Repeater {
                        model: r.steps || []
                        Body { required property string modelData; required property int index; text: (index+1)+".   "+modelData }
                    }
                    Heading { text: "Если останется время" }
                    Body { text: r.extra || "" }
                    Heading { text: "На что обратить внимание" }
                    Body { text: r.tips || "" }
                    Body { text: s.busy ? "Codex готовит рекомендации…" : r.mode || ""; color: "#536e89" }
                    RowLayout {
                        CheckBox { text: "ИИ Codex"; checked: !!s.ai; onClicked: { if (checked) { checked=false; consent.open() } else act("ai",{enabled:false}); checked=Qt.binding(()=>!!s.ai) } }
                        Item { Layout.fillWidth: true }
                        Button { text: "Обновить рекомендации"; enabled: !s.busy; onClicked: act("refresh") }
                        Button { text: "Открыть план обучения"; onClicked: plan.open() }
                    }
                }
            }
        }
    }
    Sheet {
        id: plan
        title: "План обучения   /   "+(s.student || "")
        onOpened: { picker.currentIndex=picker.model.indexOf(s.plan); load() }
        function load() { nameField.text=picker.currentText; editor.text=s.plans?.[picker.currentText] || "" }
        contentItem: ColumnLayout {
            RowLayout {
                ComboBox {
                    id: picker
                    Layout.fillWidth: true
                    model: [""].concat(Object.keys(s.plans || {}))
                    displayText: currentText || "Новый план"
                    onActivated: plan.load()
                }
                Button { text: "Назначить"; enabled: !!picker.currentText; onClicked: act("assign",{name:picker.currentText}) }
                Button { text: "Снять план"; onClicked: act("assign",{name:""}) }
                Button { text: "Из файла…"; onClicked: file.open() }
                Button { text: "Закрыть"; onClicked: plan.close() }
            }
            TextField { id: nameField; Layout.fillWidth: true; placeholderText: "Название. Для индивидуальной копии укажите новое имя" }
            Body { text: "Одна строка на задание. Номер | Название | Раздел / Тема | Условие | Комментарий | Ссылка" }
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 145
                contentWidth: availableWidth
                TextArea {
                    id: editor
                    placeholderText: "Например, 132 | Поиск корней | Теорема Виета"
                    wrapMode: TextEdit.Wrap
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                }
            }
            RowLayout {
                Button { text: "Распознать текст"; onClicked: editor.text=backend.preview("",editor.text) }
                Button {
                    text: Object.keys(s.plans || {}).includes(nameField.text.trim()) ? "Обновить для всех и назначить" : "Сохранить и назначить"
                    highlighted: true
                    background: Rectangle { radius: 8; color: "#235da5" }
                    onClicked: if(act("plan",{name:nameField.text,body:editor.text})) {
                        picker.currentIndex=picker.model.indexOf(s.plan)
                        plan.load()
                    }
                }
            }
            RowLayout {
                Heading { text: "Назначено   ·   "+(s.plan || "Нет плана") }
                Button { text: "Автовыбор"; onClicked: act("position",{n:""}) }
            }
            ListView {
                id: rows
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: s.rows || []
                ScrollBar.vertical: ScrollBar {}
                delegate: RowLayout {
                    required property var modelData
                    width: rows.width-14
                    Body { text: modelData.status; Layout.maximumWidth: 140 }
                    Body { text: "№ "+modelData.n+"  "+modelData.title+"\n"+modelData.topic+(modelData.legacy ? "\nExcel   "+modelData.legacy : "") }
                    Button { text: "Начать здесь"; onClicked: act("position",{n:modelData.n}) }
                    Button { text: modelData.skipped ? "Вернуть" : "Пропустить"; onClicked: act("skip",{n:modelData.n}) }
                    Button { text: "+ Попытка"; onClicked: add.start(modelData) }
                }
            }
        }
    }
    FileDialog {
        id: file
        nameFilters: ["Планы (*.pdf *.docx *.xlsx *.txt)"]
        onAccepted: {
            editor.text=backend.preview(selectedFile.toString(),editor.text)
            nameField.text=decodeURIComponent(selectedFile.toString().split("/").pop()).replace(/\.[^.]+$/,"")
        }
    }
    Sheet {
        id: bank
        property var topicItem: ({})
        property var tasks: []
        title: "№ "+(topicItem.n || "")+"   "+(topicItem.title || "")+"   /   "+(s.student || "")
        function start(t) {
            topicItem=t
            tasks=backend.topicTasks(t.n)
            query.clear()
            filterBox.currentIndex=0
            open()
            taskList.positionViewAtBeginning()
        }
        Connections {
            target: backend
            function onChanged() {
                if (bank.visible) bank.tasks=backend.topicTasks(bank.topicItem.n)
            }
        }
        contentItem: ColumnLayout {
            spacing: 8
            RowLayout {
                Body { text: "Делали "+bank.tasks.filter(x=>x.done).length+" из "+bank.tasks.length; font.bold: true }
                Button { text: "Доска Holst"; visible: bank.tasks.length>0; onClicked: Qt.openUrlExternally(bank.tasks[0].board) }
                Button { text: "Закрыть"; onClicked: bank.close() }
            }
            Body { text: "Отметки учитывают только попытки с полным индексом задачи."; font.pixelSize: 13 }
            RowLayout {
                TextField { id: query; Layout.fillWidth: true; placeholderText: "Индекс, подтема или источник" }
                ComboBox { id: filterBox; model: ["Все задачи","Делали","Не делали"] }
            }
            Body { text: !bank.tasks.length ? "В каталоге Holst пока нет задач по этой теме." : taskList.count ? "" : "По этому фильтру задач нет." }
            ListView {
                id: taskList
                objectName: "indexedTasks"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 4
                model: bank.tasks.filter(x=>
                    (filterBox.currentIndex===0 || x.done===(filterBox.currentIndex===1)) &&
                    (x.n+" "+x.title).toLowerCase().includes(query.text.trim().toLowerCase()))
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: entry
                    required property var modelData
                    width: taskList.width-14
                    implicitHeight: Math.max(60,taskRow.implicitHeight+12)
                    color: modelData.done ? "#edf8f2" : "#f4f6fa"
                    radius: 8
                    RowLayout {
                        id: taskRow
                        anchors.centerIn: parent
                        width: parent.width-22
                        spacing: 14
                        Label { text: entry.modelData.n; font.bold: true; color: "#214e89"; Layout.preferredWidth: 84 }
                        Body { text: entry.modelData.title }
                        ColumnLayout {
                            Layout.preferredWidth: 185
                            Layout.maximumWidth: 185
                            Body {
                                text: entry.modelData.done ? "✓ Делали   ·   "+entry.modelData.grade : "○ Не делали"
                                color: entry.modelData.done ? "#13734a" : "#586b81"
                                font.bold: true
                            }
                            Body { text: entry.modelData.stamp; font.pixelSize: 13 }
                        }
                        Button {
                            text: "+ Попытка"
                            onClicked: add.start({n:entry.modelData.n,title:entry.modelData.title,topic:bank.topicItem.title})
                        }
                    }
                }
            }
        }
    }
    Sheet {
        id: task
        title: r.heading || ""
        height: Math.min(460,page.height)
        contentItem: ColumnLayout {
            Heading { text: r.topic || "" }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth
                TextArea { text: (r.detail?.condition || "Условие не добавлено")+"\n"+(r.detail?.method || ""); readOnly: true; wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText }
            }
            RowLayout {
                Button { text: "Открыть источник"; visible: !!r.detail?.url; onClicked: Qt.openUrlExternally(r.detail.url) }
                Button { text: "+ Попытка"; onClicked: { task.close(); add.start(Object.assign({},r.detail,{n:r.primary})) } }
                Button { text: "Закрыть"; onClicked: task.close() }
            }
        }
    }
    Sheet {
        id: add
        title: "Результат попытки"
        height: 390
        width: 520
        function start(t) {
            num.text=t.n || ""; taskTitle.text=t.title || ""; subject.text=t.topic || ""
            marker.currentIndex=0; stamp.text=lastStamp || s.now
            open()
        }
        contentItem: ColumnLayout {
            RowLayout {
                TextField { id: num; placeholderText: "Номер"; Layout.fillWidth: true }
                ComboBox { id: marker; model: s.grades || [] }
            }
            TextField { id: taskTitle; placeholderText: "Название"; Layout.fillWidth: true }
            TextField { id: subject; placeholderText: "Тема"; Layout.fillWidth: true }
            TextField { id: stamp; placeholderText: "ГГГГ-ММ-ДД ЧЧ:ММ"; Layout.fillWidth: true }
            Button { text: "Сохранить"; onClicked: if(act("add",{n:num.text,grade:marker.currentIndex,title:taskTitle.text,topic:subject.text,stamp:stamp.text})) add.close() }
        }
    }
    Sheet {
        id: editSummary
        title: "Сводка занятия · локальная версия"
        onOpened: summary.text=s.lessons[lesson.currentIndex].summary
        contentItem: ColumnLayout {
            ComboBox { id: lesson; model: (s.lessons || []).map(l=>l.stamp); onActivated: summary.text=s.lessons[currentIndex].summary }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth
                TextArea { id: summary; wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText }
            }
            Button { text: "Сохранить"; onClicked: {
                let l=s.lessons[lesson.currentIndex]
                if(act("summary",{key:l.key,source:l.source,text:summary.text})) editSummary.close()
            } }
        }
    }
    Sheet {
        id: profileDialog
        title: "Общая сводка"
        height: 360
        contentItem: ColumnLayout {
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth
                TextArea { id: profile; wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText }
            }
            Button { text: "Сохранить"; onClicked: if(act("profile",{text:profile.text})) profileDialog.close() }
        }
    }
    Sheet {
        id: consent
        title: "Включить Codex для ученика?"
        width: 520
        height: 280
        standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: Body { text: "Для автоматических рекомендаций в Codex будут передаваться выбранные задания, последние попытки, комментарий и сводки ученика. Настройку можно отключить в любой момент." }
        onAccepted: act("ai",{enabled:true})
        onRejected: act("ai",{enabled:false})
    }
}
