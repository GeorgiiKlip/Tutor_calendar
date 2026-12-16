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
        ComboBox {
            objectName: "kegePicker"
            Layout.preferredWidth: 165
            enabled: !!s.student
            displayText: "Банк КЕГЭ"
            model: backend.kegeNumbers()
            textRole: "n"
            delegate: ItemDelegate {
                required property var modelData
                text: "№"+modelData.n+"   "+modelData.title
                width: parent ? parent.width : 440
            }
            popup.width: 440
            popup.x: width - 440
            onActivated: bank.start(model[index], true)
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
                            onClicked: {
                                const item=(s.rows || []).find(t=>t.n===r.primary)
                                if (item && backend.kegeBoard(item.n)) bank.start(item)
                                else backend.sendFrames()
                            }
                            ToolTip.visible: hovered
                            ToolTip.text: "Выбрать материалы для "+s.student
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
                                                    text: tile.t.indexed ? "Фреймы и задачи   "+tile.t.solved+" из "+tile.t.indexed+"   ›" : "Нет задач в каталоге"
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
        objectName: "taskBank"
        property var allTasks: []
        property var allFrames: []
        property string boardUrl
        readonly property bool kege: sourceBox.currentIndex===0
        property var topicItem: ({})
        readonly property var tasks: allTasks.filter(t=>!!t.kege===bank.kege)
        readonly property var frames: allFrames.filter(f=>!!f.kege===bank.kege)
        property var copies: ({})
        property var expanded: ({})
        property string owner
        property string feedback
        function reload() {
            allTasks=backend.topicTasks(topicItem.n)
            allFrames=backend.topicFrames(topicItem.n)
            boardUrl=backend.kegeBoard(topicItem.n)
            copies=backend.frameCopies()
            feedback=backend.frameMessage(topicItem.n)
        }
        title: "№ "+(topicItem.n || "")+"   "+(topicItem.title || "")+"   /   "+(s.student || "")
        function start(t, forceKege) {
            backend.refreshBank()
            topicItem=t
            owner=s.student; expanded=({}); reload()
            sourceBox.currentIndex=forceKege || allTasks.some(t=>t.kege) ? 0 : 1
            query.clear()
            filterBox.currentIndex=0
            open()
            taskList.positionViewAtBeginning()
        }
        onOpened: backend.checkTopicFrames(owner, topicItem.n)
        Connections {
            target: backend
            function onChanged() {
                if (!bank.visible) return
                if (bank.owner!==s.student) bank.close()
                else bank.reload()
            }
            function onCopyChanged() {
                if (bank.visible) bank.feedback=backend.frameMessage(bank.topicItem.n)
            }
            function onFramePresenceChanged() {
                if (bank.visible) bank.copies=backend.frameCopies()
            }
        }
        contentItem: ColumnLayout {
            spacing: 8
            RowLayout {
                ComboBox {
                    id: sourceBox
                    objectName: "bankSource"
                    model: ["КЕГЭ", "Старый каталог"]
                    onActivated: { query.clear(); filterBox.currentIndex=0; bank.expanded=({}); taskList.positionViewAtBeginning() }
                }
                Body { text: "Делали "+bank.tasks.filter(x=>x.done).length+" из "+bank.tasks.length; font.bold: true }
                Button {
                    objectName: "sendTopicFrames"
                    text: "Все фреймы ученику"
                    visible: bank.frames.some(frame => !!frame.id)
                    enabled: !backend.frameStatus.busy
                    onClicked: bank.kege ? backend.sendKegeFrames(bank.owner, bank.topicItem.n, "")
                                         : backend.sendTopicFrames(bank.owner, bank.topicItem.n)
                }
                Button { text: "Доска Holst"; visible: bank.kege ? !!bank.boardUrl : bank.tasks.length>0; onClicked: Qt.openUrlExternally(bank.kege ? bank.boardUrl : bank.tasks[0].board) }
                Button { text: "Закрыть"; onClicked: bank.close() }
            }
            Body {
                text: bank.kege ? "Фреймы КЕГЭ копируются целиком, включая ответы и решения." : ""
                visible: bank.kege
                font.pixelSize: 13
            }
            RowLayout {
                TextField { id: query; onTextChanged: bank.expanded=({}); Layout.fillWidth: true; placeholderText: "Индекс, подтема или источник" }
                ComboBox { id: filterBox; onActivated: bank.expanded=({}); model: ["Все задачи","Делали","Не делали"] }
            }
            Body { text: bank.feedback; color: "#235da5"; font.bold: true }
            Body { text: !bank.frames.length ? "В каталоге Holst пока нет задач по этой теме." : taskList.count ? "" : "По этому фильтру задач нет." }
            ListView {
                id: taskList
                objectName: "indexedTasks"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 4
                model: {
                    const term=query.text.trim().toLowerCase()
                    const mode=filterBox.currentIndex
                    return bank.frames.map(f=>{
                        const match=f.label.toLowerCase().includes(term)
                        const rows=f.items.filter(t=>
                            (mode===0 || t.done===(mode===1)) &&
                            (match || (t.n+" "+t.title).toLowerCase().includes(term)))
                        return {key:f.id,title:f.label,rows:rows,empty:!f.items.length && match && mode===0}
                    }).filter(f=>f.rows.length || f.empty)
                }
                ScrollBar.vertical: ScrollBar {}
                delegate: Column {
                    id: group
                    required property var modelData
                    width: taskList.width-14
                    spacing: 4
                    readonly property bool opened: bank.expanded[modelData.key] ?? (query.text.length>0 || filterBox.currentIndex!==0)
                    readonly property var copyState: bank.copies[modelData.key]
                    readonly property bool remembered: group.copyState !== undefined
                    readonly property bool onBoard: group.copyState?.present === true
                    RowLayout {
                        width: parent.width
                        Button {
                            objectName: "toggleFrame"
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            enabled: group.modelData.rows.length>0
                            contentItem: Label {
                                text: (group.opened ? "▾  " : "▸  ")+group.modelData.title+"    ·    "+group.modelData.rows.filter(t=>t.done).length+" из "+group.modelData.rows.length
                                wrapMode: Text.Wrap
                                font.bold: true
                                color: "#214e89"
                                verticalAlignment: Text.AlignVCenter
                            }
                            onClicked: {
                                let next=Object.assign({},bank.expanded)
                                next[group.modelData.key]=!group.opened
                                bank.expanded=next
                            }
                        }
                        Rectangle {
                            objectName: "frameRefreshedMarker"
                            visible: group.onBoard && group.copyState?.refreshed === true
                            Layout.preferredWidth: 18
                            Layout.preferredHeight: 18
                            radius: width / 2
                            color: "#be343a"
                            Accessible.role: Accessible.Indicator
                            Accessible.name: "Обновление фрейма выполнено"
                            Label { anchors.centerIn: parent; text: "✓"; color: "white"; font.pixelSize: 13; font.bold: true }
                            HoverHandler { id: refreshedHover }
                            ToolTip.visible: refreshedHover.hovered
                            ToolTip.text: "Обновление фрейма выполнено"
                        }
                        Label {
                            objectName: "framePresence"
                            visible: !!group.modelData.key && group.remembered
                            text: group.onBoard ? "На доске" : "Не найден на доске"
                            color: group.onBoard ? "#13734a" : "#586b81"
                        }
                        Button {
                            objectName: "sendFrame"
                            visible: !!group.modelData.key
                            enabled: !backend.frameStatus.busy
                            text: group.remembered ? "Обновить" : "Фрейм ученику"
                            ToolTip.visible: hovered && group.remembered
                            ToolTip.text: "Проверить фрейм на доске и добавить заново, если его нет"
                            onClicked: bank.kege ? backend.sendKegeFrames(bank.owner, bank.topicItem.n, group.modelData.key)
                                                 : backend.sendFrame(bank.owner, bank.topicItem.n, group.modelData.key, group.remembered)
                        }
                    }
                    Repeater {
                        model: group.opened ? group.modelData.rows : []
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
                                Label { text: entry.modelData.n; font.bold: true; color: "#214e89"; Layout.preferredWidth: 127 }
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
