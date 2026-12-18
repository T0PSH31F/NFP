import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var hudState
    spacing: 8

    readonly property var tabs: ["Tasks", "RAG", "Collab", "Evals/AI", "Fleet"]
    property int selectedSectionIdx: 0
    property string todoFilter: "open" // open | active | blocked | all | done
    property bool thoughtBoxOpen: false
    property bool timersOpen: false
    property var expandedTasks: ({})
    property bool detailEditing: false
    property bool detailShowBlockerForm: false
    readonly property var detailTask: hudState.selectedTask()
    property string ragIngestMode: "note" // note | path
    property string docFilter: ""

    function activeSection() {
        const secs = hudState.todoSections && hudState.todoSections.length ? hudState.todoSections : ["Erik", "Ideas"];
        return secs[selectedSectionIdx % secs.length];
    }

    function cycleSection() {
        const secs = hudState.todoSections && hudState.todoSections.length ? hudState.todoSections : ["Erik", "Ideas"];
        selectedSectionIdx = (selectedSectionIdx + 1) % secs.length;
        hudState.playSfx("tab_click.wav");
    }

    function isTaskExpanded(uid) {
        return !!expandedTasks[String(uid)];
    }

    function toggleTaskExpanded(uid) {
        const next = Object.assign({}, expandedTasks);
        const k = String(uid);
        next[k] = !next[k];
        expandedTasks = next;
        hudState.playSfx("tab_click.wav");
    }

    function filteredTodos() {
        const all = hudState.todos || [];
        return all.filter(function(t) {
            if (todoFilter === "open") return t.status !== "done";
            if (todoFilter === "active") return t.status === "active";
            if (todoFilter === "blocked") return Boolean(t.blocked);
            if (todoFilter === "done") return t.status === "done";
            return true;
        });
    }

    function filteredRagDocs() {
        const docs = (hudState.rag && hudState.rag.documents) ? hudState.rag.documents : [];
        const q = docFilter.trim().toLowerCase();
        if (!q) return docs;
        return docs.filter(function(d) {
            return (d.source || "").toLowerCase().indexOf(q) !== -1
                || (d.format || "").toLowerCase().indexOf(q) !== -1;
        });
    }

    function fmtNum(n) {
        const v = Number(n || 0);
        if (v >= 1000000) return (v / 1000000).toFixed(2) + "M";
        if (v >= 1000) return (v / 1000).toFixed(1) + "K";
        return String(Math.round(v));
    }

    // Header
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        Text {
            text: "AGENT COMMAND"
            color: hudState.colorText
            font.pixelSize: 13
            font.weight: Font.Bold
            font.letterSpacing: 1.0
            Layout.fillWidth: true
        }
        Text {
            text: hudState.recording ? "● REC" : hudState.orbLabel
            color: hudState.recording ? hudState.colorError : hudState.orbColor1
            font.pixelSize: 10
            font.family: "JetBrainsMono Nerd Font"
            font.bold: true
        }
        Button {
            text: hudState.sfxEnabled ? "SFX" : "MUTE"
            onClicked: {
                hudState.sfxEnabled = !hudState.sfxEnabled;
                hudState.playSfx("tab_click.wav");
            }
            background: Rectangle {
                radius: 4
                color: hudState.colorSurfaceLow
                border.color: Qt.rgba(1, 1, 1, 0.14)
                border.width: 1
            }
            contentItem: Text {
                text: parent.text
                color: hudState.colorMuted
                font.pixelSize: 10
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
        }
        Button {
            text: "✕"
            onClicked: hudState.toggleRight()
            background: Rectangle {
                radius: 4
                color: hudState.colorSurfaceLow
            }
            contentItem: Text {
                text: "✕"
                color: hudState.colorMuted
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
        }
    }

    // Alert strip if approvals or disk alerts exist
    Rectangle {
        visible: (hudState.approvals && hudState.approvals.length > 0) || (hudState.diskHealth && hudState.diskHealth.alerts > 0)
        Layout.fillWidth: true
        height: 26
        radius: 5
        color: Qt.rgba(hudState.colorError.r, hudState.colorError.g, hudState.colorError.b, 0.16)
        border.width: 1
        border.color: hudState.colorError
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 8
            anchors.rightMargin: 8
            Text {
                text: (hudState.diskHealth.alerts > 0 ? "⚠ " + hudState.diskHealth.alerts + " disk alert(s)  " : "")
                    + (hudState.approvals.length > 0 ? "⏳ " + hudState.approvals.length + " pending approval(s)" : "")
                color: hudState.colorText
                font.pixelSize: 10
                font.bold: true
                Layout.fillWidth: true
            }
            Text {
                text: "Fleet →"
                color: hudState.colorPrimary
                font.pixelSize: 10
            }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: hudState.setRightTab(4)
        }
    }

    // Tab strip
    RowLayout {
        Layout.fillWidth: true
        spacing: 4
        Repeater {
            model: root.tabs
            Rectangle {
                required property int index
                required property string modelData
                Layout.fillWidth: true
                height: 28
                radius: 5
                color: hudState.rightTab === index
                    ? Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.18)
                    : hudState.colorSurfaceLow
                border.width: 1
                border.color: hudState.rightTab === index ? hudState.colorPrimary : "transparent"

                Text {
                    anchors.centerIn: parent
                    text: {
                        if (index === 0 && hudState.openTodoCount > 0)
                            return modelData + " " + hudState.openTodoCount;
                        if (index === 1 && hudState.rag && hudState.rag.activeJobCount > 0)
                            return modelData + " ●";
                        if (index === 4 && ((hudState.approvals && hudState.approvals.length > 0) || hudState.diskHealth.alerts > 0))
                            return modelData + " !";
                        return modelData;
                    }
                    color: hudState.rightTab === index ? hudState.colorText : hudState.colorMuted
                    font.pixelSize: 10
                    font.weight: hudState.rightTab === index ? Font.DemiBold : Font.Normal
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: hudState.setRightTab(index)
                }
            }
        }
    }

    // Tab views
    StackLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        currentIndex: hudState.rightTab

        // ═══════════════════════════════════════════════════════════════
        // TAB 0: Tasks, Fold-downs & Task Detail Page
        // ═══════════════════════════════════════════════════════════════
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ScrollView {
                anchors.fill: parent
                clip: true
                visible: !root.detailTask
                ColumnLayout {
                    width: root.width - 8
                    spacing: 8

                // Quick Add Bar
                Rectangle {
                    Layout.fillWidth: true
                    height: 44
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: Qt.rgba(1, 1, 1, 0.08)

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 6
                        spacing: 5

                        Rectangle {
                            height: 28
                            width: secLbl.implicitWidth + 14
                            radius: 4
                            color: Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.16)
                            Text {
                                id: secLbl
                                anchors.centerIn: parent
                                text: root.activeSection()
                                color: hudState.colorPrimary
                                font.pixelSize: 10
                                font.bold: true
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.cycleSection()
                            }
                        }

                        TextField {
                            id: newTodoInput
                            Layout.fillWidth: true
                            height: 30
                            placeholderText: "New task..."
                            color: hudState.colorText
                            placeholderTextColor: hudState.colorMuted
                            font.pixelSize: 11
                            onAccepted: {
                                hudState.addTodo(text, root.activeSection(), false);
                                text = "";
                            }
                            background: Rectangle {
                                radius: 4
                                color: Qt.rgba(0, 0, 0, 0.25)
                                border.width: 1
                                border.color: newTodoInput.activeFocus ? hudState.colorPrimary : Qt.rgba(1, 1, 1, 0.1)
                            }
                        }

                        Button {
                            text: "+"
                            implicitWidth: 30
                            implicitHeight: 28
                            onClicked: {
                                hudState.addTodo(newTodoInput.text, root.activeSection(), false);
                                newTodoInput.text = "";
                            }
                            background: Rectangle { radius: 4; color: hudState.colorPrimary }
                            contentItem: Text { text: "+"; color: hudState.colorSurface; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                        }

                        Button {
                            text: hudState.todoBusy ? "..." : "Plan"
                            implicitWidth: 44
                            implicitHeight: 28
                            onClicked: {
                                hudState.addTodo(newTodoInput.text, root.activeSection(), true);
                                newTodoInput.text = "";
                            }
                            background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.22); border.width: 1; border.color: hudState.colorTertiary }
                            contentItem: Text { text: parent.text; color: hudState.colorTertiary; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                        }
                    }
                }

                // Collapsible Stream-of-Consciousness & Voice Dictation Card
                Rectangle {
                    Layout.fillWidth: true
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: hudState.recording ? hudState.colorError : Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.25)
                    implicitHeight: thoughtCol.implicitHeight + 12

                    ColumnLayout {
                        id: thoughtCol
                        anchors.fill: parent
                        anchors.margins: 6
                        spacing: 6

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: (root.thoughtBoxOpen ? "▾ " : "▸ ") + "THOUGHT DICTATION & CAPTURE"
                                color: hudState.colorTertiary
                                font.pixelSize: 10
                                font.bold: true
                                Layout.fillWidth: true
                            }
                            Rectangle {
                                height: 22
                                width: micLbl.implicitWidth + 12
                                radius: 4
                                color: hudState.recording ? hudState.colorError : Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.16)
                                Text {
                                    id: micLbl
                                    anchors.centerIn: parent
                                    text: hudState.recording ? "⏹ Stop STT" : "🎙 Dictate"
                                    color: hudState.recording ? hudState.colorSurface : hudState.colorPrimary
                                    font.pixelSize: 10
                                    font.bold: true
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        root.thoughtBoxOpen = true;
                                        hudState.toggleDictation("thought");
                                    }
                                }
                            }
                            MouseArea {
                                Layout.preferredWidth: 28
                                Layout.preferredHeight: 22
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.thoughtBoxOpen = !root.thoughtBoxOpen
                                Text {
                                    anchors.centerIn: parent
                                    text: root.thoughtBoxOpen ? "−" : "+"
                                    color: hudState.colorMuted
                                    font.pixelSize: 12
                                }
                            }
                        }

                        ColumnLayout {
                            visible: root.thoughtBoxOpen
                            Layout.fillWidth: true
                            spacing: 6

                            TextArea {
                                id: thoughtArea
                                Layout.fillWidth: true
                                Layout.preferredHeight: 74
                                wrapMode: Text.WordWrap
                                placeholderText: "Dump stream-of-consciousness thoughts or hit Dictate (Whisper STT)..."
                                color: hudState.colorText
                                placeholderTextColor: hudState.colorMuted
                                font.pixelSize: 11
                                Component.onCompleted: text = hudState.thoughtDraft
                                onTextChanged: {
                                    if (hudState.thoughtDraft !== text)
                                        hudState.thoughtDraft = text;
                                }
                                Connections {
                                    target: hudState
                                    function onThoughtDraftChanged() {
                                        if (thoughtArea.text !== hudState.thoughtDraft)
                                            thoughtArea.text = hudState.thoughtDraft;
                                    }
                                }
                                background: Rectangle {
                                    radius: 4
                                    color: Qt.rgba(0, 0, 0, 0.25)
                                    border.width: 1
                                    border.color: thoughtArea.activeFocus ? hudState.colorTertiary : Qt.rgba(1, 1, 1, 0.1)
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                Button {
                                    Layout.fillWidth: true
                                    text: "→ Break into Todos"
                                    onClicked: {
                                        hudState.breakdownThought(thoughtArea.text, root.activeSection(), "todos");
                                        hudState.thoughtDraft = "";
                                    }
                                    background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.18); border.width: 1; border.color: hudState.colorPrimary }
                                    contentItem: Text { text: parent.text; color: hudState.colorText; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                                Button {
                                    Layout.fillWidth: true
                                    text: "→ EverOS Note"
                                    onClicked: {
                                        hudState.breakdownThought(thoughtArea.text, root.activeSection(), "note");
                                        hudState.thoughtDraft = "";
                                    }
                                    background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.18); border.width: 1; border.color: hudState.colorSecondary }
                                    contentItem: Text { text: parent.text; color: hudState.colorText; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                                Button {
                                    text: "Collab"
                                    onClicked: {
                                        if (thoughtArea.text.trim()) {
                                            hudState.collabDraft = thoughtArea.text.trim();
                                            hudState.thoughtDraft = "";
                                        }
                                        hudState.setRightTab(2);
                                    }
                                    background: Rectangle { radius: 4; color: hudState.colorSurface; border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.14) }
                                    contentItem: Text { text: parent.text; color: hudState.colorMuted; font.pixelSize: 10; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                            }
                        }

                        Text {
                            visible: hudState.todoStatusMessage !== ""
                            text: hudState.todoStatusMessage
                            color: hudState.colorTertiary
                            font.pixelSize: 10
                            wrapMode: Text.WordWrap
                            Layout.fillWidth: true
                        }
                    }
                }

                // Undo Accidental Complete Banner
                Rectangle {
                    visible: hudState.lastCompletedLine >= 0
                    Layout.fillWidth: true
                    height: 28
                    radius: 5
                    color: Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.14)
                    border.width: 1
                    border.color: hudState.colorTertiary
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        anchors.rightMargin: 6
                        Text {
                            text: "Checked off task"
                            color: hudState.colorText
                            font.pixelSize: 10
                            Layout.fillWidth: true
                        }
                        Rectangle {
                            height: 20
                            width: undoLbl.implicitWidth + 12
                            radius: 4
                            color: hudState.colorTertiary
                            Text { id: undoLbl; anchors.centerIn: parent; text: "Undo"; color: hudState.colorSurface; font.pixelSize: 9; font.bold: true }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hudState.undoLastComplete() }
                        }
                        Text {
                            text: "✕"
                            color: hudState.colorMuted
                            font.pixelSize: 10
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { hudState.lastCompletedLine = -1; hudState.todoStatusMessage = ""; } }
                        }
                    }
                }

                // Filter Strip
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Repeater {
                        model: [
                            { id: "open", label: "Open (" + hudState.openTodoCount + ")" },
                            { id: "active", label: "Active (" + hudState.activeTodoCount + ")" },
                            { id: "blocked", label: "Blocked (" + hudState.blockedTodoCount + ")" },
                            { id: "all", label: "All (" + (hudState.todos ? hudState.todos.length : 0) + ")" },
                            { id: "done", label: "Done" }
                        ]
                        Rectangle {
                            required property var modelData
                            Layout.fillWidth: true
                            height: 24
                            radius: 4
                            color: root.todoFilter === modelData.id
                                ? (modelData.id === "blocked" ? Qt.rgba(hudState.colorError.r, hudState.colorError.g, hudState.colorError.b, 0.24) : Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.22))
                                : hudState.colorSurfaceLow
                            border.width: 1
                            border.color: root.todoFilter === modelData.id
                                ? (modelData.id === "blocked" ? hudState.colorError : hudState.colorPrimary)
                                : (modelData.id === "blocked" && hudState.blockedTodoCount > 0 ? Qt.rgba(hudState.colorError.r, hudState.colorError.g, hudState.colorError.b, 0.5) : "transparent")
                            Text {
                                anchors.centerIn: parent
                                text: modelData.label
                                color: modelData.id === "blocked" && hudState.blockedTodoCount > 0
                                    ? hudState.colorError
                                    : (root.todoFilter === modelData.id ? hudState.colorText : hudState.colorMuted)
                                font.pixelSize: 9
                                font.bold: modelData.id === "blocked" && hudState.blockedTodoCount > 0
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.todoFilter = modelData.id
                            }
                        }
                    }
                }

                // Simplified Project-First Task Cards with 3 Distinct Click Targets
                Repeater {
                    model: root.filteredTodos()
                    Rectangle {
                        id: taskCard
                        required property var modelData
                        readonly property string taskUid: modelData.taskKey || String(modelData.line)
                        readonly property bool expanded: root.isTaskExpanded(taskUid)
                        readonly property var subs: modelData.subtasks || []
                        readonly property int subDoneCount: {
                            var c = 0;
                            for (var i = 0; i < subs.length; i++) if (subs[i].done) c++;
                            return c;
                        }
                        Layout.fillWidth: true
                        radius: 6
                        color: hudState.colorSurfaceLow
                        border.width: 1
                        border.color: modelData.blocked
                            ? Qt.rgba(hudState.colorError.r, hudState.colorError.g, hudState.colorError.b, 0.7)
                            : (modelData.status === "active"
                                ? Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.5)
                                : Qt.rgba(1, 1, 1, 0.08))
                        implicitHeight: taskInner.implicitHeight + 12

                        ColumnLayout {
                            id: taskInner
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 6
                            spacing: 6

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6

                                // 1. Left Checkbox ONLY -> checks/unchecks Done <-> Open
                                Rectangle {
                                    Layout.preferredWidth: 26
                                    Layout.preferredHeight: 26
                                    Layout.alignment: Qt.AlignTop
                                    radius: 5
                                    color: Qt.rgba(0, 0, 0, 0.28)
                                    border.width: 1
                                    border.color: modelData.blocked ? hudState.colorError
                                        : (modelData.done ? hudState.colorTertiary
                                        : (modelData.status === "active" ? "#ffb300" : Qt.rgba(1, 1, 1, 0.16)))
                                    Text {
                                        anchors.centerIn: parent
                                        text: modelData.done ? "✓" : (modelData.blocked ? "!" : (modelData.status === "active" ? ">" : " "))
                                        color: modelData.done ? hudState.colorTertiary
                                            : (modelData.blocked ? hudState.colorError
                                            : (modelData.status === "active" ? "#ffb300" : hudState.colorMuted))
                                        font.family: "JetBrainsMono Nerd Font"
                                        font.pixelSize: 12
                                        font.bold: true
                                    }
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: hudState.toggleTodo(modelData.line)
                                    }
                                }

                                // 2. Center Body -> opens Full Task Detail Page
                                Item {
                                    Layout.fillWidth: true
                                    implicitHeight: cardBodyCol.implicitHeight
                                    ColumnLayout {
                                        id: cardBodyCol
                                        anchors.top: parent.top
                                        anchors.left: parent.left
                                        anchors.right: parent.right
                                        spacing: 3

                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: 5
                                            // Project Pill
                                            Rectangle {
                                                height: 15
                                                width: projLbl.implicitWidth + 10
                                                radius: 3
                                                color: Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.18)
                                                Text {
                                                    id: projLbl
                                                    anchors.centerIn: parent
                                                    text: modelData.project || modelData.section || "Task"
                                                    color: hudState.colorPrimary
                                                    font.pixelSize: 8
                                                    font.bold: true
                                                }
                                            }
                                            // Assignee Pill
                                            Rectangle {
                                                height: 15
                                                width: ownerLbl.implicitWidth + 8
                                                radius: 3
                                                color: (modelData.assignee === "Erik")
                                                    ? Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.2)
                                                    : Qt.rgba(1, 1, 1, 0.08)
                                                Text {
                                                    id: ownerLbl
                                                    anchors.centerIn: parent
                                                    text: (modelData.assignee === "Erik") ? "Erik · Remind" : ("@" + (modelData.assignee || "agent").toLowerCase())
                                                    color: (modelData.assignee === "Erik") ? hudState.colorSecondary : hudState.colorMuted
                                                    font.pixelSize: 8
                                                    font.bold: true
                                                }
                                            }
                                            // Blocked Pill
                                            Rectangle {
                                                visible: Boolean(modelData.blocked)
                                                height: 15
                                                width: blkLbl.implicitWidth + 8
                                                radius: 3
                                                color: hudState.colorError
                                                Text { id: blkLbl; anchors.centerIn: parent; text: "BLOCKED"; color: hudState.colorSurface; font.pixelSize: 8; font.bold: true }
                                            }
                                            Item { Layout.fillWidth: true }
                                        }

                                        Text {
                                            text: modelData.displayTitle || modelData.text
                                            color: modelData.done ? hudState.colorMuted : hudState.colorText
                                            font.pixelSize: 11
                                            font.weight: Font.Medium
                                            font.strikeout: !!modelData.done
                                            wrapMode: Text.WordWrap
                                            maximumLineCount: 2
                                            elide: Text.ElideRight
                                            Layout.fillWidth: true
                                        }
                                    }
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            root.detailEditing = false;
                                            root.detailShowBlockerForm = false;
                                            hudState.selectedTaskKey = taskCard.taskUid;
                                            hudState.playSfx("tab_click.wav");
                                        }
                                    }
                                }

                                // 3. Right Subtask Fold Toggle -> unfolds/folds inline subtasks ONLY
                                Rectangle {
                                    Layout.preferredWidth: Math.max(36, foldLbl.implicitWidth + 12)
                                    Layout.preferredHeight: 28
                                    Layout.alignment: Qt.AlignTop
                                    radius: 5
                                    color: taskCard.expanded
                                        ? Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.16)
                                        : Qt.rgba(1, 1, 1, 0.05)
                                    Text {
                                        id: foldLbl
                                        anchors.centerIn: parent
                                        text: (taskCard.subs.length > 0 ? (taskCard.subDoneCount + "/" + taskCard.subs.length + " ") : "")
                                            + (taskCard.expanded ? "▾" : "▸")
                                        color: taskCard.subs.length > 0 ? hudState.colorTertiary : hudState.colorMuted
                                        font.pixelSize: 10
                                        font.family: "JetBrainsMono Nerd Font"
                                        font.bold: true
                                    }
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: root.toggleTaskExpanded(taskCard.taskUid)
                                    }
                                }
                            }

                            // Inline Fold-down Subtasks
                            ColumnLayout {
                                visible: taskCard.expanded
                                Layout.fillWidth: true
                                Layout.leftMargin: 10
                                spacing: 4

                                Text {
                                    visible: Boolean(modelData.blocked && modelData.blockerReason)
                                    text: "⚠ Blocked: " + (modelData.blockerReason || "")
                                    color: hudState.colorError
                                    font.pixelSize: 9
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }

                                Repeater {
                                    model: taskCard.subs
                                    Item {
                                        required property var modelData
                                        Layout.fillWidth: true
                                        implicitHeight: Math.max(20, subRow.implicitHeight)
                                        RowLayout {
                                            id: subRow
                                            anchors.fill: parent
                                            spacing: 6
                                            Text {
                                                text: modelData.done ? "[x]" : "[ ]"
                                                color: modelData.done ? hudState.colorTertiary : hudState.colorPrimary
                                                font.family: "JetBrainsMono Nerd Font"
                                                font.pixelSize: 10
                                            }
                                            Text {
                                                text: modelData.text
                                                color: modelData.done ? hudState.colorMuted : hudState.colorText
                                                font.pixelSize: 10
                                                font.strikeout: !!modelData.done
                                                wrapMode: Text.WordWrap
                                                Layout.fillWidth: true
                                            }
                                        }
                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: hudState.toggleTodo(modelData.line)
                                        }
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.topMargin: 2
                                    spacing: 4
                                    TextField {
                                        id: subInput
                                        Layout.fillWidth: true
                                        height: 24
                                        placeholderText: "+ Add step..."
                                        color: hudState.colorText
                                        placeholderTextColor: hudState.colorMuted
                                        font.pixelSize: 10
                                        onAccepted: {
                                            hudState.addSubtask(modelData.line, text);
                                            text = "";
                                        }
                                        background: Rectangle {
                                            radius: 4
                                            color: Qt.rgba(0, 0, 0, 0.25)
                                            border.width: 1
                                            border.color: subInput.activeFocus ? hudState.colorPrimary : Qt.rgba(1, 1, 1, 0.1)
                                        }
                                    }
                                    Button {
                                        text: "+"
                                        implicitWidth: 26
                                        implicitHeight: 24
                                        onClicked: {
                                            hudState.addSubtask(modelData.line, subInput.text);
                                            subInput.text = "";
                                        }
                                        background: Rectangle { radius: 4; color: hudState.colorPrimary }
                                        contentItem: Text { text: "+"; color: hudState.colorSurface; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                    }
                                    Button {
                                        text: hudState.todoBusy ? "..." : "AI Steps"
                                        implicitHeight: 24
                                        onClicked: hudState.breakDownTask(modelData.line)
                                        background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.18); border.width: 1; border.color: hudState.colorTertiary }
                                        contentItem: Text { text: parent.text; color: hudState.colorTertiary; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                    }
                                }
                            }
                        }
                    }
                }

                // Collapsible Timers
                Rectangle {
                    Layout.fillWidth: true
                    radius: 6
                    color: hudState.colorSurfaceLow
                    implicitHeight: timerHead.implicitHeight + (root.timersOpen ? timerListCol.implicitHeight + 18 : 12)

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 6
                        spacing: 4
                        Item {
                            id: timerHead
                            Layout.fillWidth: true
                            implicitHeight: Math.max(20, timerLbl.implicitHeight)
                            Text {
                                id: timerLbl
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.left: parent.left
                                anchors.right: parent.right
                                text: (root.timersOpen ? "▾ " : "▸ ") + "SCHEDULED TIMERS (" + (hudState.timers ? hudState.timers.length : 0) + ")"
                                color: hudState.colorMuted
                                font.pixelSize: 10
                                font.bold: true
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.timersOpen = !root.timersOpen
                            }
                        }
                        ColumnLayout {
                            id: timerListCol
                            visible: root.timersOpen
                            Layout.fillWidth: true
                            spacing: 4
                            Repeater {
                                model: hudState.timers
                                RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Text { text: modelData.unit; color: hudState.colorText; font.pixelSize: 10; font.family: "JetBrainsMono Nerd Font"; Layout.fillWidth: true }
                                    Text { text: modelData.next || "--"; color: hudState.colorMuted; font.pixelSize: 9; font.family: "JetBrainsMono Nerd Font" }
                                }
                            }
                        }
                    }
                }
            }
            } // end List ScrollView

            // ═══════════════════════════════════════════════════════════════
            // TASK DETAIL PAGE (opens when clicking anywhere on a task card)
            // ═══════════════════════════════════════════════════════════════
            ScrollView {
                anchors.fill: parent
                clip: true
                visible: Boolean(root.detailTask)
                ColumnLayout {
                    id: detailCol
                    width: root.width - 8
                    spacing: 8
                    readonly property var task: root.detailTask || ({ line: -1, project: "", assignee: "Erik", section: "Erik", status: "open", blocked: false, blockerReason: "", unblockAction: "", displayTitle: "", text: "", reportPath: "", comments: [], taskChat: [], subtasks: [], reminder: null })

                    // Top Navigation + Quick GLaDOS Alert
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Button {
                            text: "← Tasks"
                            implicitHeight: 26
                            onClicked: hudState.selectedTaskKey = ""
                            background: Rectangle { radius: 4; color: hudState.colorSurfaceLow; border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.14) }
                            contentItem: Text { text: "← Tasks"; color: hudState.colorPrimary; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                        }
                        Rectangle {
                            height: 22
                            width: detProjLbl.implicitWidth + 12
                            radius: 4
                            color: Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.18)
                            Text { id: detProjLbl; anchors.centerIn: parent; text: detailCol.task.project || "Task"; color: hudState.colorPrimary; font.pixelSize: 10; font.bold: true }
                        }
                        Item { Layout.fillWidth: true }
                        Button {
                            text: "🔊 GLaDOS Alert"
                            implicitHeight: 26
                            onClicked: hudState.triggerGladosAlert(
                                detailCol.task.line,
                                (detailCol.task.project || "Task") + ": " + (detailCol.task.displayTitle || "Attention"),
                                detailCol.task.blockerReason || detailCol.task.displayTitle || detailCol.task.text,
                                detailCol.task.unblockAction || "Open HUD Task Detail to review or resume.",
                                Boolean(detailCol.task.blocked)
                            )
                            background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.18); border.width: 1; border.color: hudState.colorSecondary }
                            contentItem: Text { text: parent.text; color: hudState.colorSecondary; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                        }
                    }

                    // Status Selector Chips
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        Repeater {
                            model: ["open", "active", "blocked", "done"]
                            Rectangle {
                                required property string modelData
                                Layout.fillWidth: true
                                height: 24
                                radius: 4
                                readonly property bool isCur: detailCol.task.status === modelData
                                color: isCur
                                    ? (modelData === "blocked" ? hudState.colorError : (modelData === "done" ? hudState.colorTertiary : hudState.colorPrimary))
                                    : hudState.colorSurfaceLow
                                border.width: 1
                                border.color: isCur ? "transparent" : Qt.rgba(1, 1, 1, 0.12)
                                Text {
                                    anchors.centerIn: parent
                                    text: modelData.toUpperCase()
                                    color: isCur ? hudState.colorSurface : hudState.colorMuted
                                    font.pixelSize: 9
                                    font.bold: true
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        if (modelData === "blocked") {
                                            root.detailShowBlockerForm = true;
                                        }
                                        hudState.setTodoStatus(detailCol.task.line, modelData);
                                    }
                                }
                            }
                        }
                    }

                    // Blocker / Stopped Reasoning Card
                    Rectangle {
                        visible: Boolean(detailCol.task.blocked || detailCol.task.blockerReason || root.detailShowBlockerForm)
                        Layout.fillWidth: true
                        radius: 6
                        color: Qt.rgba(hudState.colorError.r, hudState.colorError.g, hudState.colorError.b, 0.14)
                        border.width: 1
                        border.color: hudState.colorError
                        implicitHeight: blkDetailCol.implicitHeight + 14

                        ColumnLayout {
                            id: blkDetailCol
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 7
                            spacing: 5

                            RowLayout {
                                Layout.fillWidth: true
                                Text {
                                    text: detailCol.task.blocked ? "⛔ PROGRESS STOPPED / BLOCKED" : "FLAG BLOCKER"
                                    color: hudState.colorError
                                    font.pixelSize: 10
                                    font.bold: true
                                    Layout.fillWidth: true
                                }
                                Button {
                                    visible: Boolean(detailCol.task.blocked)
                                    text: "✓ Unblock & Resume"
                                    implicitHeight: 22
                                    onClicked: {
                                        root.detailShowBlockerForm = false;
                                        hudState.commentTodo(detailCol.task.line, "", false, "", "", true);
                                    }
                                    background: Rectangle { radius: 4; color: hudState.colorTertiary }
                                    contentItem: Text { text: parent.text; color: hudState.colorSurface; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                            }

                            Text {
                                visible: Boolean(detailCol.task.blockerReason)
                                text: "Why stopped: " + (detailCol.task.blockerReason || "")
                                color: hudState.colorText
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }
                            Text {
                                visible: Boolean(detailCol.task.unblockAction)
                                text: "To unblock: " + (detailCol.task.unblockAction || "")
                                color: hudState.colorTertiary
                                font.pixelSize: 10
                                font.bold: true
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }

                            ColumnLayout {
                                visible: root.detailShowBlockerForm
                                Layout.fillWidth: true
                                spacing: 4
                                TextField {
                                    id: blkReasonInput
                                    Layout.fillWidth: true
                                    height: 26
                                    placeholderText: "Reason progress stopped..."
                                    color: hudState.colorText
                                    placeholderTextColor: hudState.colorMuted
                                    font.pixelSize: 10
                                    background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.3); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.14) }
                                }
                                TextField {
                                    id: blkActionInput
                                    Layout.fillWidth: true
                                    height: 26
                                    placeholderText: "What needs to be done to unblock..."
                                    color: hudState.colorText
                                    placeholderTextColor: hudState.colorMuted
                                    font.pixelSize: 10
                                    background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.3); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.14) }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 4
                                    Button {
                                        text: "Save Blocker"
                                        implicitHeight: 24
                                        onClicked: {
                                            hudState.commentTodo(detailCol.task.line, "", true, blkReasonInput.text, blkActionInput.text, false);
                                            blkReasonInput.text = "";
                                            blkActionInput.text = "";
                                            root.detailShowBlockerForm = false;
                                        }
                                        background: Rectangle { radius: 4; color: hudState.colorError }
                                        contentItem: Text { text: parent.text; color: hudState.colorSurface; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                    }
                                    Button {
                                        text: "Save + GLaDOS Alert"
                                        implicitHeight: 24
                                        onClicked: {
                                            const rs = blkReasonInput.text;
                                            const ac = blkActionInput.text;
                                            hudState.commentTodo(detailCol.task.line, "", true, rs, ac, false);
                                            hudState.triggerGladosAlert(detailCol.task.line, (detailCol.task.project || "Task") + " Blocked", rs || detailCol.task.displayTitle, ac, true);
                                            blkReasonInput.text = "";
                                            blkActionInput.text = "";
                                            root.detailShowBlockerForm = false;
                                        }
                                        background: Rectangle { radius: 4; color: hudState.colorSecondary }
                                        contentItem: Text { text: parent.text; color: hudState.colorSurface; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                    }
                                }
                            }
                        }
                    }

                    // Title, Spec, Edit & Agent Reassignment Card
                    Rectangle {
                        Layout.fillWidth: true
                        radius: 6
                        color: hudState.colorSurfaceLow
                        border.width: 1
                        border.color: Qt.rgba(1, 1, 1, 0.08)
                        implicitHeight: detailMetaCol.implicitHeight + 14

                        ColumnLayout {
                            id: detailMetaCol
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 7
                            spacing: 6

                            RowLayout {
                                Layout.fillWidth: true
                                Text {
                                    text: detailCol.task.displayTitle || detailCol.task.text
                                    color: hudState.colorText
                                    font.pixelSize: 12
                                    font.bold: true
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }
                                Button {
                                    text: root.detailEditing ? "Cancel" : "Edit"
                                    implicitHeight: 22
                                    onClicked: {
                                        root.detailEditing = !root.detailEditing;
                                        if (root.detailEditing) {
                                            editTitleField.text = detailCol.task.text || "";
                                            editProjectField.text = detailCol.task.project || "";
                                        }
                                    }
                                    background: Rectangle { radius: 4; color: hudState.colorSurface; border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.14) }
                                    contentItem: Text { text: parent.text; color: hudState.colorMuted; font.pixelSize: 9; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                            }

                            ColumnLayout {
                                visible: root.detailEditing
                                Layout.fillWidth: true
                                spacing: 4
                                TextField {
                                    id: editTitleField
                                    Layout.fillWidth: true
                                    height: 28
                                    placeholderText: "Full task text..."
                                    color: hudState.colorText
                                    font.pixelSize: 10
                                    background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.3); border.width: 1; border.color: hudState.colorPrimary }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 4
                                    TextField {
                                        id: editProjectField
                                        Layout.fillWidth: true
                                        height: 26
                                        placeholderText: "Project label (e.g. NFP, Streaming-Liberation, Personal)"
                                        color: hudState.colorText
                                        placeholderTextColor: hudState.colorMuted
                                        font.pixelSize: 10
                                        background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.3); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.12) }
                                    }
                                    Button {
                                        text: "Save"
                                        implicitHeight: 26
                                        onClicked: {
                                            hudState.editTodoItem(detailCol.task.line, editTitleField.text, editProjectField.text);
                                            root.detailEditing = false;
                                        }
                                        background: Rectangle { radius: 4; color: hudState.colorPrimary }
                                        contentItem: Text { text: "Save"; color: hudState.colorSurface; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                    }
                                }
                            }

                            Text {
                                visible: !root.detailEditing && Boolean(detailCol.task.text && detailCol.task.text !== detailCol.task.displayTitle)
                                text: detailCol.task.text || ""
                                color: hudState.colorMuted
                                font.pixelSize: 9
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }

                            // Assign Owner / Agent
                            Text {
                                text: "ASSIGNED TO" + (detailCol.task.assignee === "Erik" ? " (Personal · saves agent tokens)" : "")
                                color: hudState.colorMuted
                                font.pixelSize: 8
                                font.bold: true
                            }
                            Flow {
                                Layout.fillWidth: true
                                spacing: 4
                                Repeater {
                                    model: ["Erik", "Hermes", "Pi", "OpenCode", "Claude", "Antigravity"]
                                    Rectangle {
                                        required property string modelData
                                        readonly property bool activeOwner: (detailCol.task.assignee || "").toLowerCase() === modelData.toLowerCase()
                                        height: 22
                                        width: assignLbl.implicitWidth + 12
                                        radius: 4
                                        color: activeOwner ? hudState.colorPrimary : hudState.colorSurface
                                        border.width: 1
                                        border.color: activeOwner ? hudState.colorPrimary : Qt.rgba(1, 1, 1, 0.12)
                                        Text {
                                            id: assignLbl
                                            anchors.centerIn: parent
                                            text: modelData === "Erik" ? "Erik (Personal)" : ("@" + modelData.toLowerCase())
                                            color: activeOwner ? hudState.colorSurface : hudState.colorText
                                            font.pixelSize: 9
                                            font.bold: activeOwner
                                        }
                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: hudState.reassignTodo(detailCol.task.line, modelData)
                                        }
                                    }
                                }
                            }

                            // Personal Reminder / Alarm Scheduler (ideal for Erik personal tasks)
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                Text {
                                    text: detailCol.task.reminder ? ("⏰ Set " + detailCol.task.reminder.in + " @" + detailCol.task.reminder.setAt) : "⏰ Remind:"
                                    color: detailCol.task.reminder ? hudState.colorTertiary : hudState.colorMuted
                                    font.pixelSize: 9
                                    font.bold: Boolean(detailCol.task.reminder)
                                }
                                Repeater {
                                    model: ["15m", "30m", "1h", "2h"]
                                    Rectangle {
                                        required property string modelData
                                        height: 20
                                        width: 30
                                        radius: 3
                                        color: hudState.colorSurface
                                        border.width: 1
                                        border.color: Qt.rgba(1, 1, 1, 0.12)
                                        Text { anchors.centerIn: parent; text: modelData; color: hudState.colorText; font.pixelSize: 8 }
                                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hudState.scheduleReminder(detailCol.task.line, modelData) }
                                    }
                                }
                                TextField {
                                    id: customRemindInput
                                    Layout.fillWidth: true
                                    height: 22
                                    placeholderText: "e.g. 45m"
                                    color: hudState.colorText
                                    placeholderTextColor: hudState.colorMuted
                                    font.pixelSize: 9
                                    onAccepted: { hudState.scheduleReminder(detailCol.task.line, text); text = ""; }
                                    background: Rectangle { radius: 3; color: Qt.rgba(0, 0, 0, 0.25); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.1) }
                                }
                            }
                        }
                    }

                    // Agent Comments & Step Progress
                    Rectangle {
                        Layout.fillWidth: true
                        radius: 6
                        color: hudState.colorSurfaceLow
                        border.width: 1
                        border.color: Qt.rgba(1, 1, 1, 0.08)
                        implicitHeight: cmtCol.implicitHeight + 14

                        ColumnLayout {
                            id: cmtCol
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 7
                            spacing: 5

                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: "AGENT COMMENTS & BLOCK LOG"; color: hudState.colorPrimary; font.pixelSize: 9; font.bold: true; Layout.fillWidth: true }
                                Button {
                                    text: root.detailShowBlockerForm ? "Hide Blocker" : "⚠ Blocker"
                                    implicitHeight: 20
                                    onClicked: root.detailShowBlockerForm = !root.detailShowBlockerForm
                                    background: Rectangle { radius: 3; color: Qt.rgba(hudState.colorError.r, hudState.colorError.g, hudState.colorError.b, 0.16) }
                                    contentItem: Text { text: parent.text; color: hudState.colorError; font.pixelSize: 8; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                            }

                            Text {
                                visible: !(detailCol.task.comments && detailCol.task.comments.length > 0)
                                text: "No agent comments yet. Agents post progress updates and blocker reasons here via nfp-todo / GladOS-alert.py."
                                color: hudState.colorMuted
                                font.pixelSize: 9
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }

                            Repeater {
                                model: detailCol.task.comments || []
                                Rectangle {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    radius: 4
                                    color: modelData.kind === "blocker"
                                        ? Qt.rgba(hudState.colorError.r, hudState.colorError.g, hudState.colorError.b, 0.14)
                                        : Qt.rgba(0, 0, 0, 0.22)
                                    implicitHeight: cmtItemCol.implicitHeight + 8
                                    ColumnLayout {
                                        id: cmtItemCol
                                        anchors.top: parent.top
                                        anchors.left: parent.left
                                        anchors.right: parent.right
                                        anchors.margins: 4
                                        spacing: 2
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Text { text: "@" + (modelData.author || "agent"); color: modelData.kind === "blocker" ? hudState.colorError : hudState.colorTertiary; font.pixelSize: 8; font.bold: true }
                                            Text { text: modelData.time || ""; color: hudState.colorMuted; font.pixelSize: 8; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight }
                                        }
                                        Text { text: modelData.text || ""; color: hudState.colorText; font.pixelSize: 9; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                                    }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                TextField {
                                    id: detailCommentInput
                                    Layout.fillWidth: true
                                    height: 24
                                    placeholderText: "Add progress note or unblock instruction..."
                                    color: hudState.colorText
                                    placeholderTextColor: hudState.colorMuted
                                    font.pixelSize: 10
                                    onAccepted: { hudState.commentTodo(detailCol.task.line, text, false, "", "", false); text = ""; }
                                    background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.25); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.1) }
                                }
                                Button {
                                    text: "Post"
                                    implicitHeight: 24
                                    onClicked: { hudState.commentTodo(detailCol.task.line, detailCommentInput.text, false, "", "", false); detailCommentInput.text = ""; }
                                    background: Rectangle { radius: 4; color: hudState.colorPrimary }
                                    contentItem: Text { text: "Post"; color: hudState.colorSurface; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                            }
                        }
                    }

                    // Subtasks Checklist
                    Rectangle {
                        Layout.fillWidth: true
                        radius: 6
                        color: hudState.colorSurfaceLow
                        border.width: 1
                        border.color: Qt.rgba(1, 1, 1, 0.08)
                        implicitHeight: detSubCol.implicitHeight + 14

                        ColumnLayout {
                            id: detSubCol
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 7
                            spacing: 5

                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: "STEPS (" + (detailCol.task.doneCount || 0) + "/" + (detailCol.task.totalCount || 0) + ")"; color: hudState.colorTertiary; font.pixelSize: 9; font.bold: true; Layout.fillWidth: true }
                                Button {
                                    text: hudState.todoBusy ? "..." : "✨ AI Steps"
                                    implicitHeight: 22
                                    onClicked: hudState.breakDownTask(detailCol.task.line)
                                    background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.18); border.width: 1; border.color: hudState.colorTertiary }
                                    contentItem: Text { text: parent.text; color: hudState.colorTertiary; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                            }

                            Repeater {
                                model: detailCol.task.subtasks || []
                                Item {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    implicitHeight: Math.max(20, detSubRow.implicitHeight)
                                    RowLayout {
                                        id: detSubRow
                                        anchors.fill: parent
                                        spacing: 6
                                        Text { text: modelData.done ? "[x]" : "[ ]"; color: modelData.done ? hudState.colorTertiary : hudState.colorPrimary; font.family: "JetBrainsMono Nerd Font"; font.pixelSize: 10 }
                                        Text { text: modelData.text || ""; color: modelData.done ? hudState.colorMuted : hudState.colorText; font.pixelSize: 10; font.strikeout: !!modelData.done; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                                    }
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hudState.toggleTodo(modelData.line) }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                TextField {
                                    id: detAddStepInput
                                    Layout.fillWidth: true
                                    height: 24
                                    placeholderText: "+ Add step..."
                                    color: hudState.colorText
                                    placeholderTextColor: hudState.colorMuted
                                    font.pixelSize: 10
                                    onAccepted: { hudState.addSubtask(detailCol.task.line, text); text = ""; }
                                    background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.25); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.1) }
                                }
                                Button {
                                    text: "+ Step"
                                    implicitHeight: 24
                                    onClicked: { hudState.addSubtask(detailCol.task.line, detAddStepInput.text); detAddStepInput.text = ""; }
                                    background: Rectangle { radius: 4; color: hudState.colorPrimary }
                                    contentItem: Text { text: "+ Step"; color: hudState.colorSurface; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                            }
                        }
                    }

                    // Task-Scoped Chat / Modify
                    Rectangle {
                        Layout.fillWidth: true
                        radius: 6
                        color: hudState.colorSurfaceLow
                        border.width: 1
                        border.color: Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.25)
                        implicitHeight: tChatCol.implicitHeight + 14

                        ColumnLayout {
                            id: tChatCol
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 7
                            spacing: 5

                            Text { text: "TASK ASSISTANT (CHAT / MODIFY)"; color: hudState.colorPrimary; font.pixelSize: 9; font.bold: true }

                            Repeater {
                                model: detailCol.task.taskChat || []
                                Rectangle {
                                    required property var modelData
                                    readonly property bool isU: modelData.role === "user"
                                    Layout.fillWidth: true
                                    radius: 4
                                    color: isU ? Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.14) : Qt.rgba(0, 0, 0, 0.22)
                                    implicitHeight: tcTxt.implicitHeight + 8
                                    Text {
                                        id: tcTxt
                                        anchors.top: parent.top
                                        anchors.left: parent.left
                                        anchors.right: parent.right
                                        anchors.margins: 4
                                        text: (isU ? "Erik: " : "AI: ") + (modelData.content || "")
                                        color: hudState.colorText
                                        font.pixelSize: 9
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                Button {
                                    text: hudState.recording ? "⏹" : "🎙"
                                    implicitWidth: 28
                                    implicitHeight: 26
                                    onClicked: hudState.toggleDictation("task")
                                    background: Rectangle { radius: 4; color: hudState.recording ? hudState.colorError : hudState.colorSurface; border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.14) }
                                    contentItem: Text { text: parent.text; color: hudState.colorText; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                                TextField {
                                    id: taskChatField
                                    Layout.fillWidth: true
                                    height: 26
                                    placeholderText: "Ask AI about this task or how to unblock..."
                                    color: hudState.colorText
                                    placeholderTextColor: hudState.colorMuted
                                    font.pixelSize: 10
                                    Component.onCompleted: text = hudState.taskChatDraft
                                    onTextChanged: { if (hudState.taskChatDraft !== text) hudState.taskChatDraft = text; }
                                    Connections {
                                        target: hudState
                                        function onTaskChatDraftChanged() {
                                            if (taskChatField.text !== hudState.taskChatDraft)
                                                taskChatField.text = hudState.taskChatDraft;
                                        }
                                    }
                                    onAccepted: { hudState.sendTaskChat(detailCol.task.line, text); hudState.taskChatDraft = ""; }
                                    background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.25); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.1) }
                                }
                                Button {
                                    text: hudState.taskChatBusy ? "..." : "Ask"
                                    implicitHeight: 26
                                    onClicked: { hudState.sendTaskChat(detailCol.task.line, taskChatField.text); hudState.taskChatDraft = ""; }
                                    background: Rectangle { radius: 4; color: hudState.colorPrimary }
                                    contentItem: Text { text: parent.text; color: hudState.colorSurface; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                            }
                        }
                    }
                }
            } // end Detail ScrollView
        } // end Tab 0 Item

        // ═══════════════════════════════════════════════════════════════
        // TAB 1: RAG Knowledge & Ingest System (Brain Service :8010)
        // ═══════════════════════════════════════════════════════════════
        ScrollView {
            clip: true
            ColumnLayout {
                width: root.width - 8
                spacing: 8

                // Brain Status & Workers
                Rectangle {
                    Layout.fillWidth: true
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: hudState.rag.up
                        ? Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.35)
                        : Qt.rgba(hudState.colorError.r, hudState.colorError.g, hudState.colorError.b, 0.45)
                    implicitHeight: ragStatusCol.implicitHeight + 14

                    ColumnLayout {
                        id: ragStatusCol
                        anchors.fill: parent
                        anchors.margins: 7
                        spacing: 5

                        RowLayout {
                            Layout.fillWidth: true
                            Rectangle {
                                width: 8; height: 8; radius: 4
                                color: hudState.rag.up ? hudState.colorTertiary : hudState.colorError
                            }
                            Text {
                                text: "BRAIN RAG"
                                color: hudState.colorText
                                font.pixelSize: 11
                                font.bold: true
                                Layout.fillWidth: true
                            }
                            Text {
                                text: (hudState.rag.docCount || 0) + " docs · " + (hudState.rag.chunkCount || 0) + " chunks"
                                color: hudState.colorPrimary
                                font.pixelSize: 10
                                font.family: "JetBrainsMono Nerd Font"
                                font.bold: true
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Text {
                                text: "Model: " + (hudState.rag.embedModel || "nomic-embed-text")
                                color: hudState.colorMuted
                                font.pixelSize: 9
                                font.family: "JetBrainsMono Nerd Font"
                                Layout.fillWidth: true
                            }
                            Text {
                                text: "API: " + ((hudState.rag.workers && hudState.rag.workers.brainService) || "?")
                                color: (hudState.rag.workers && hudState.rag.workers.brainService === "active") ? hudState.colorTertiary : hudState.colorError
                                font.pixelSize: 9
                            }
                            Text {
                                text: "Watch: " + ((hudState.rag.workers && hudState.rag.workers.brainWatcher) || "?")
                                color: (hudState.rag.workers && hudState.rag.workers.brainWatcher === "active") ? hudState.colorTertiary : hudState.colorMuted
                                font.pixelSize: 9
                            }
                            Text {
                                text: "Honcho: " + ((hudState.rag.workers && hudState.rag.workers.honchoDeriver) || "?")
                                color: (hudState.rag.workers && hudState.rag.workers.honchoDeriver === "active") ? hudState.colorTertiary : hudState.colorMuted
                                font.pixelSize: 9
                            }
                        }

                        Text {
                            visible: !!(hudState.rag.workers && hudState.rag.workers.watcherActivity)
                            text: hudState.rag.workers.watcherActivity
                            color: hudState.colorMuted
                            font.pixelSize: 9
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }
                }

                // Active / Queued / Recent Ingest Jobs
                Rectangle {
                    visible: (hudState.rag.queue && hudState.rag.queue.length > 0) || (hudState.rag.workers && hudState.rag.workers.recentEvents && hudState.rag.workers.recentEvents.length > 0)
                    Layout.fillWidth: true
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: Qt.rgba(1, 1, 1, 0.08)
                    implicitHeight: queueCol.implicitHeight + 12

                    ColumnLayout {
                        id: queueCol
                        anchors.fill: parent
                        anchors.margins: 6
                        spacing: 4

                        Text {
                            text: "INGEST QUEUE & WORKER ACTIVITY"
                            color: hudState.colorMuted
                            font.pixelSize: 9
                            font.bold: true
                        }

                        Repeater {
                            model: (hudState.rag.queue || []).slice().reverse().slice(0, 4)
                            RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: 6
                                Rectangle {
                                    width: stateTxt.implicitWidth + 8
                                    height: 16
                                    radius: 3
                                    color: modelData.state === "ingesting" ? "#ffb300"
                                        : (modelData.state === "error" ? hudState.colorError : hudState.colorTertiary)
                                    Text {
                                        id: stateTxt
                                        anchors.centerIn: parent
                                        text: (modelData.state || "done").toUpperCase()
                                        color: hudState.colorSurface
                                        font.pixelSize: 8
                                        font.bold: true
                                    }
                                }
                                Text {
                                    text: (modelData.target || "") + " — " + (modelData.detail || "")
                                    color: hudState.colorText
                                    font.pixelSize: 9
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                            }
                        }

                        Repeater {
                            model: (hudState.rag.workers && hudState.rag.workers.recentEvents) ? hudState.rag.workers.recentEvents.slice(-2) : []
                            Text {
                                required property string modelData
                                text: "· " + modelData
                                color: hudState.colorMuted
                                font.pixelSize: 9
                                font.family: "JetBrainsMono Nerd Font"
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }
                    }
                }

                // Ask RAG
                Rectangle {
                    Layout.fillWidth: true
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.25)
                    implicitHeight: askCol.implicitHeight + 12

                    ColumnLayout {
                        id: askCol
                        anchors.fill: parent
                        anchors.margins: 6
                        spacing: 6

                        Text {
                            text: "ASK BRAIN KNOWLEDGE BASE"
                            color: hudState.colorPrimary
                            font.pixelSize: 9
                            font.bold: true
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            TextField {
                                id: ragQueryInput
                                Layout.fillWidth: true
                                height: 28
                                placeholderText: "Ask a question across indexed books & notes..."
                                color: hudState.colorText
                                placeholderTextColor: hudState.colorMuted
                                font.pixelSize: 11
                                Component.onCompleted: text = hudState.ragQuestionDraft
                                onTextChanged: {
                                    if (hudState.ragQuestionDraft !== text)
                                        hudState.ragQuestionDraft = text;
                                }
                                Connections {
                                    target: hudState
                                    function onRagQuestionDraftChanged() {
                                        if (ragQueryInput.text !== hudState.ragQuestionDraft)
                                            ragQueryInput.text = hudState.ragQuestionDraft;
                                    }
                                }
                                onAccepted: hudState.askRag(text)
                                background: Rectangle {
                                    radius: 4
                                    color: Qt.rgba(0, 0, 0, 0.25)
                                    border.width: 1
                                    border.color: ragQueryInput.activeFocus ? hudState.colorPrimary : Qt.rgba(1, 1, 1, 0.1)
                                }
                            }
                            Button {
                                text: hudState.recording ? "⏹" : "🎙"
                                implicitWidth: 28
                                implicitHeight: 28
                                onClicked: hudState.toggleDictation("rag")
                                background: Rectangle {
                                    radius: 4
                                    color: hudState.recording ? hudState.colorError : hudState.colorSurface
                                    border.width: 1
                                    border.color: Qt.rgba(1, 1, 1, 0.14)
                                }
                                contentItem: Text { text: parent.text; color: hudState.colorText; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            }
                            Button {
                                text: hudState.ragBusy ? "..." : "Ask"
                                implicitWidth: 44
                                implicitHeight: 28
                                onClicked: hudState.askRag(ragQueryInput.text)
                                background: Rectangle { radius: 4; color: hudState.colorPrimary }
                                contentItem: Text { text: parent.text; color: hudState.colorSurface; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            }
                        }

                        Text {
                            visible: hudState.ragAnswer !== ""
                            text: hudState.ragAnswer
                            color: hudState.colorText
                            font.pixelSize: 11
                            wrapMode: Text.WordWrap
                            Layout.fillWidth: true
                        }

                        Repeater {
                            model: hudState.ragSources || []
                            Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                radius: 4
                                color: Qt.rgba(0, 0, 0, 0.22)
                                implicitHeight: srcCol.implicitHeight + 8
                                ColumnLayout {
                                    id: srcCol
                                    anchors.fill: parent
                                    anchors.margins: 4
                                    spacing: 2
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text { text: modelData.source || "source"; color: hudState.colorTertiary; font.pixelSize: 9; font.bold: true; elide: Text.ElideRight; Layout.fillWidth: true }
                                        Text { text: "score " + (modelData.score || 0); color: hudState.colorMuted; font.pixelSize: 9; font.family: "JetBrainsMono Nerd Font" }
                                    }
                                    Text { text: modelData.text || ""; color: hudState.colorMuted; font.pixelSize: 9; wrapMode: Text.WordWrap; maximumLineCount: 3; elide: Text.ElideRight; Layout.fillWidth: true }
                                }
                            }
                        }
                    }
                }

                // Ingest New Information
                Rectangle {
                    Layout.fillWidth: true
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: Qt.rgba(1, 1, 1, 0.08)
                    implicitHeight: ingestCol.implicitHeight + 12

                    ColumnLayout {
                        id: ingestCol
                        anchors.fill: parent
                        anchors.margins: 6
                        spacing: 6

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: "INGEST INTO RAG"
                                color: hudState.colorTertiary
                                font.pixelSize: 9
                                font.bold: true
                                Layout.fillWidth: true
                            }
                            Rectangle {
                                height: 20
                                width: modeNoteLbl.implicitWidth + 10
                                radius: 3
                                color: root.ragIngestMode === "note" ? hudState.colorPrimary : hudState.colorSurface
                                Text { id: modeNoteLbl; anchors.centerIn: parent; text: "Text / Note"; color: root.ragIngestMode === "note" ? hudState.colorSurface : hudState.colorMuted; font.pixelSize: 9; font.bold: true }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.ragIngestMode = "note" }
                            }
                            Rectangle {
                                height: 20
                                width: modePathLbl.implicitWidth + 10
                                radius: 3
                                color: root.ragIngestMode === "path" ? hudState.colorPrimary : hudState.colorSurface
                                Text { id: modePathLbl; anchors.centerIn: parent; text: "File / Dir"; color: root.ragIngestMode === "path" ? hudState.colorSurface : hudState.colorMuted; font.pixelSize: 9; font.bold: true }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.ragIngestMode = "path" }
                            }
                        }

                        ColumnLayout {
                            visible: root.ragIngestMode === "note"
                            Layout.fillWidth: true
                            spacing: 4
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                TextField {
                                    id: ragSourceInput
                                    Layout.fillWidth: true
                                    height: 24
                                    placeholderText: "Source / title..."
                                    color: hudState.colorText
                                    placeholderTextColor: hudState.colorMuted
                                    font.pixelSize: 10
                                    background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.25); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.1) }
                                }
                                TextField {
                                    id: ragTagsInput
                                    Layout.preferredWidth: 110
                                    height: 24
                                    placeholderText: "tags (comma)"
                                    color: hudState.colorText
                                    placeholderTextColor: hudState.colorMuted
                                    font.pixelSize: 10
                                    background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.25); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.1) }
                                }
                            }
                            TextArea {
                                id: ragRememberArea
                                Layout.fillWidth: true
                                Layout.preferredHeight: 54
                                wrapMode: Text.WordWrap
                                placeholderText: "Paste fact, design spec, or snippet to embed directly..."
                                color: hudState.colorText
                                placeholderTextColor: hudState.colorMuted
                                font.pixelSize: 10
                                background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.25); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.1) }
                            }
                            Button {
                                Layout.fillWidth: true
                                text: hudState.ragBusy ? "Ingesting..." : "Remember in Brain"
                                onClicked: {
                                    hudState.rememberInRag(ragRememberArea.text, ragSourceInput.text, ragTagsInput.text);
                                    ragRememberArea.text = "";
                                }
                                background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.2); border.width: 1; border.color: hudState.colorTertiary }
                                contentItem: Text { text: parent.text; color: hudState.colorTertiary; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            }
                        }

                        RowLayout {
                            visible: root.ragIngestMode === "path"
                            Layout.fillWidth: true
                            spacing: 4
                            TextField {
                                id: ragPathInput
                                Layout.fillWidth: true
                                height: 28
                                placeholderText: "~/Notes/EverOS/... or /path/to/file.pdf"
                                color: hudState.colorText
                                placeholderTextColor: hudState.colorMuted
                                font.pixelSize: 10
                                font.family: "JetBrainsMono Nerd Font"
                                onAccepted: {
                                    hudState.ingestRagPath(text);
                                    text = "";
                                }
                                background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.25); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.1) }
                            }
                            Button {
                                text: hudState.ragBusy ? "..." : "Ingest"
                                implicitHeight: 28
                                onClicked: {
                                    hudState.ingestRagPath(ragPathInput.text);
                                    ragPathInput.text = "";
                                }
                                background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.2); border.width: 1; border.color: hudState.colorTertiary }
                                contentItem: Text { text: parent.text; color: hudState.colorTertiary; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            }
                        }

                        Text {
                            visible: hudState.ragStatusMessage !== ""
                            text: hudState.ragStatusMessage
                            color: hudState.colorPrimary
                            font.pixelSize: 9
                            wrapMode: Text.WordWrap
                            Layout.fillWidth: true
                        }
                    }
                }

                // Indexed Corpus Browser
                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        text: "INDEXED CORPUS (" + root.filteredRagDocs().length + ")"
                        color: hudState.colorMuted
                        font.pixelSize: 9
                        font.bold: true
                        Layout.fillWidth: true
                    }
                    TextField {
                        Layout.preferredWidth: 150
                        height: 24
                        placeholderText: "Filter corpus..."
                        color: hudState.colorText
                        placeholderTextColor: hudState.colorMuted
                        font.pixelSize: 10
                        onTextChanged: root.docFilter = text
                        background: Rectangle { radius: 4; color: hudState.colorSurfaceLow; border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.1) }
                    }
                }

                Repeater {
                    model: root.filteredRagDocs()
                    Rectangle {
                        required property var modelData
                        Layout.fillWidth: true
                        height: 32
                        radius: 5
                        color: hudState.colorSurfaceLow
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 8
                            anchors.rightMargin: 8
                            spacing: 6
                            Rectangle {
                                width: fmtLbl.implicitWidth + 8
                                height: 16
                                radius: 3
                                color: Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.16)
                                Text { id: fmtLbl; anchors.centerIn: parent; text: (modelData.format || "doc").toUpperCase(); color: hudState.colorPrimary; font.pixelSize: 8; font.bold: true }
                            }
                            Text {
                                text: modelData.source || "Document"
                                color: hudState.colorText
                                font.pixelSize: 10
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                            Text {
                                text: (modelData.chunks || 0) + " ch"
                                color: hudState.colorMuted
                                font.pixelSize: 9
                                font.family: "JetBrainsMono Nerd Font"
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                hudState.ragQuestionDraft = "Summarize key concepts in " + (modelData.source || "this document");
                                hudState.playSfx("tab_click.wav");
                            }
                        }
                    }
                }
            }
        }

        // ═══════════════════════════════════════════════════════════════
        // TAB 2: Project & Thought Collaboration
        // ═══════════════════════════════════════════════════════════════
        ColumnLayout {
            spacing: 8

            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Rectangle {
                    Layout.fillWidth: true
                    height: 26
                    radius: 5
                    color: hudState.collabContextLine >= 0
                        ? Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.16)
                        : hudState.colorSurfaceLow
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        anchors.rightMargin: 6
                        Text {
                            text: hudState.collabContextLine >= 0
                                ? ("Focus: " + hudState.collabContextLabel)
                                : ("Context: Open Todos (" + hudState.openTodoCount + ") + Notes")
                            color: hudState.collabContextLine >= 0 ? hudState.colorPrimary : hudState.colorMuted
                            font.pixelSize: 10
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                        Text {
                            visible: hudState.collabContextLine >= 0
                            text: "✕"
                            color: hudState.colorMuted
                            font.pixelSize: 10
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    hudState.collabContextLine = -1;
                                    hudState.collabContextLabel = "";
                                }
                            }
                        }
                    }
                }
                Button {
                    text: "Reset"
                    implicitHeight: 26
                    onClicked: hudState.resetCollab()
                    background: Rectangle { radius: 4; color: hudState.colorSurfaceLow; border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.12) }
                    contentItem: Text { text: "Reset"; color: hudState.colorMuted; font.pixelSize: 10; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                }
            }

            // Conversation stream
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                ColumnLayout {
                    width: root.width - 10
                    spacing: 8

                    Text {
                        visible: !hudState.collabHistory || hudState.collabHistory.length === 0
                        text: "Think aloud, brainstorm a project, or discuss a focused task from Tasks.\nTurn any reply directly into EverOS TODO steps or a saved Note."
                        color: hudState.colorMuted
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }

                    Repeater {
                        model: hudState.collabHistory || []
                        Rectangle {
                            required property var modelData
                            readonly property bool isUser: modelData.role === "user"
                            Layout.fillWidth: true
                            radius: 6
                            color: isUser
                                ? Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.14)
                                : hudState.colorSurfaceLow
                            border.width: 1
                            border.color: isUser
                                ? Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.35)
                                : Qt.rgba(1, 1, 1, 0.08)
                            implicitHeight: msgCol.implicitHeight + 12

                            ColumnLayout {
                                id: msgCol
                                anchors.fill: parent
                                anchors.margins: 6
                                spacing: 4
                                Text {
                                    text: isUser ? "ERIK" : "COLLABORATOR"
                                    color: isUser ? hudState.colorPrimary : hudState.colorTertiary
                                    font.pixelSize: 9
                                    font.bold: true
                                }
                                Text {
                                    text: modelData.content || ""
                                    color: hudState.colorText
                                    font.pixelSize: 11
                                    wrapMode: Text.WordWrap
                                    Layout.fillWidth: true
                                }
                                RowLayout {
                                    visible: !isUser
                                    spacing: 6
                                    Button {
                                        text: "→ Push Plan to Todos"
                                        implicitHeight: 22
                                        onClicked: hudState.breakdownThought(modelData.content || "", root.activeSection(), "todos")
                                        background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.16) }
                                        contentItem: Text { text: parent.text; color: hudState.colorPrimary; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                    }
                                    Button {
                                        text: "→ Save Note"
                                        implicitHeight: 22
                                        onClicked: hudState.saveNote("Collab Session", modelData.content || "")
                                        background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.16) }
                                        contentItem: Text { text: parent.text; color: hudState.colorTertiary; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // Composer
            RowLayout {
                Layout.fillWidth: true
                spacing: 4
                Button {
                    text: hudState.recording ? "⏹" : "🎙"
                    implicitWidth: 30
                    implicitHeight: 32
                    onClicked: hudState.toggleDictation("collab")
                    background: Rectangle {
                        radius: 6
                        color: hudState.recording ? hudState.colorError : hudState.colorSurfaceLow
                        border.width: 1
                        border.color: Qt.rgba(1, 1, 1, 0.14)
                    }
                    contentItem: Text { text: parent.text; color: hudState.colorText; font.pixelSize: 12; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                }
                TextField {
                    id: collabInput
                    Layout.fillWidth: true
                    height: 32
                    placeholderText: "Collaborate on thoughts or projects..."
                    color: hudState.colorText
                    placeholderTextColor: hudState.colorMuted
                    font.pixelSize: 11
                    Component.onCompleted: text = hudState.collabDraft
                    onTextChanged: {
                        if (hudState.collabDraft !== text)
                            hudState.collabDraft = text;
                    }
                    Connections {
                        target: hudState
                        function onCollabDraftChanged() {
                            if (collabInput.text !== hudState.collabDraft)
                                collabInput.text = hudState.collabDraft;
                        }
                    }
                    onAccepted: {
                        hudState.sendCollab(text);
                        hudState.collabDraft = "";
                    }
                    background: Rectangle {
                        radius: 6
                        color: hudState.colorSurfaceLow
                        border.width: 1
                        border.color: collabInput.activeFocus ? hudState.colorPrimary : Qt.rgba(1, 1, 1, 0.14)
                    }
                }
                Button {
                    text: hudState.collabBusy ? "..." : "Send"
                    implicitHeight: 32
                    onClicked: {
                        hudState.sendCollab(collabInput.text);
                        hudState.collabDraft = "";
                    }
                    background: Rectangle { radius: 6; color: hudState.colorPrimary }
                    contentItem: Text { text: parent.text; color: hudState.colorSurface; font.pixelSize: 11; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                }
            }
        }

        // ═══════════════════════════════════════════════════════════════
        // TAB 3: Evals, Langfuse, AGY Quota & Tokens
        // ═══════════════════════════════════════════════════════════════
        ScrollView {
            clip: true
            ColumnLayout {
                width: root.width - 8
                spacing: 8

                // AGY Quota Card
                Rectangle {
                    Layout.fillWidth: true
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: Qt.rgba(1, 1, 1, 0.08)
                    implicitHeight: agyCol.implicitHeight + 14

                    ColumnLayout {
                        id: agyCol
                        anchors.fill: parent
                        anchors.margins: 7
                        spacing: 6

                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "ANTIGRAVITY (AGY) QUOTA"; color: hudState.colorPrimary; font.pixelSize: 10; font.bold: true; Layout.fillWidth: true }
                            Text { text: (hudState.agy && hudState.agy.plan) ? hudState.agy.plan : "Offline"; color: hudState.colorTertiary; font.pixelSize: 10; font.bold: true }
                        }

                        Repeater {
                            model: (hudState.agy && hudState.agy.buckets) ? hudState.agy.buckets : []
                            ColumnLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: 2
                                RowLayout {
                                    Layout.fillWidth: true
                                    Text { text: modelData.label || "Model"; color: hudState.colorText; font.pixelSize: 10; Layout.fillWidth: true }
                                    Text {
                                        readonly property real rem: Number(modelData.remPct !== undefined ? modelData.remPct : (modelData.remainingPct || 0))
                                        text: Math.round(rem) + "%" + (modelData.resetIn ? (" · " + modelData.resetIn) : "")
                                        color: rem < 25 ? hudState.colorError : hudState.colorMuted
                                        font.pixelSize: 9
                                        font.family: "JetBrainsMono Nerd Font"
                                    }
                                }
                                Rectangle {
                                    Layout.fillWidth: true
                                    height: 5
                                    radius: 3
                                    color: Qt.rgba(1, 1, 1, 0.08)
                                    Rectangle {
                                        readonly property real rem: Number(modelData.remPct !== undefined ? modelData.remPct : (modelData.remainingPct || 0))
                                        height: parent.height
                                        radius: 3
                                        width: parent.width * Math.max(0.02, Math.min(1.0, rem / 100.0))
                                        color: rem < 25 ? hudState.colorError : hudState.colorTertiary
                                    }
                                }
                            }
                        }
                    }
                }

                // ExtremeRouter & OmniRoute Tokens/Cost
                Rectangle {
                    Layout.fillWidth: true
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: Qt.rgba(1, 1, 1, 0.08)
                    implicitHeight: usageCol.implicitHeight + 14

                    ColumnLayout {
                        id: usageCol
                        anchors.fill: parent
                        anchors.margins: 7
                        spacing: 6

                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "TOKENS & ROUTER SPEND (7D)"; color: hudState.colorSecondary; font.pixelSize: 10; font.bold: true; Layout.fillWidth: true }
                            Text { text: "$" + Number(hudState.routerUsage.costUsd || 0).toFixed(2); color: hudState.colorText; font.pixelSize: 12; font.family: "JetBrainsMono Nerd Font"; font.bold: true }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Column {
                                Layout.fillWidth: true
                                Text { text: "PROMPT"; color: hudState.colorMuted; font.pixelSize: 8 }
                                Text { text: root.fmtNum(hudState.routerUsage.promptTokens); color: hudState.colorText; font.pixelSize: 11; font.family: "JetBrainsMono Nerd Font"; font.bold: true }
                            }
                            Column {
                                Layout.fillWidth: true
                                Text { text: "COMPLETION"; color: hudState.colorMuted; font.pixelSize: 8 }
                                Text { text: root.fmtNum(hudState.routerUsage.completionTokens); color: hudState.colorText; font.pixelSize: 11; font.family: "JetBrainsMono Nerd Font"; font.bold: true }
                            }
                            Column {
                                Layout.fillWidth: true
                                Text { text: "REQ / OMNI"; color: hudState.colorMuted; font.pixelSize: 8 }
                                Text { text: (hudState.routerUsage.requests || 0) + " / " + (hudState.routerUsage.omniCalls || 0); color: hudState.colorTertiary; font.pixelSize: 11; font.family: "JetBrainsMono Nerd Font"; font.bold: true }
                            }
                        }

                        Repeater {
                            model: (hudState.routerUsage.providers || [])
                            RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                Text { text: modelData.name || modelData.provider || "provider"; color: hudState.colorMuted; font.pixelSize: 9; Layout.fillWidth: true }
                                Text {
                                    text: (modelData.requests || 0) + " req · " + root.fmtNum(modelData.tokens) + " tok · $" + Number(modelData.costUsd || 0).toFixed(2)
                                    color: hudState.colorText
                                    font.pixelSize: 9
                                    font.family: "JetBrainsMono Nerd Font"
                                }
                            }
                        }
                    }
                }

                // Langfuse Card
                Rectangle {
                    Layout.fillWidth: true
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: Qt.rgba(1, 1, 1, 0.08)
                    implicitHeight: lfCol.implicitHeight + 14

                    ColumnLayout {
                        id: lfCol
                        anchors.fill: parent
                        anchors.margins: 7
                        spacing: 6

                        RowLayout {
                            Layout.fillWidth: true
                            Rectangle { width: 7; height: 7; radius: 4; color: hudState.langfuse.up ? hudState.colorTertiary : hudState.colorError }
                            Text { text: "LANGFUSE OBSERVABILITY"; color: hudState.colorText; font.pixelSize: 10; font.bold: true; Layout.fillWidth: true }
                            Button {
                                text: "Open UI ↗"
                                implicitHeight: 22
                                onClicked: hudState.openExternalUrl(hudState.langfuse.url || "http://127.0.0.1:3005")
                                background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.16) }
                                contentItem: Text { text: parent.text; color: hudState.colorPrimary; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Column {
                                Layout.fillWidth: true
                                Text { text: "TRACES"; color: hudState.colorMuted; font.pixelSize: 8 }
                                Text { text: String(hudState.langfuse.traces || 0); color: hudState.colorText; font.pixelSize: 11; font.family: "JetBrainsMono Nerd Font"; font.bold: true }
                            }
                            Column {
                                Layout.fillWidth: true
                                Text { text: "OBS"; color: hudState.colorMuted; font.pixelSize: 8 }
                                Text { text: String(hudState.langfuse.observations || 0); color: hudState.colorText; font.pixelSize: 11; font.family: "JetBrainsMono Nerd Font"; font.bold: true }
                            }
                            Column {
                                Layout.fillWidth: true
                                Text { text: "TOKENS / COST"; color: hudState.colorMuted; font.pixelSize: 8 }
                                Text { text: root.fmtNum(hudState.langfuse.tokens) + " · $" + Number(hudState.langfuse.costUsd || 0).toFixed(2); color: hudState.colorTertiary; font.pixelSize: 11; font.family: "JetBrainsMono Nerd Font"; font.bold: true }
                            }
                        }
                    }
                }

                // NFP Evals & Harness Card
                Rectangle {
                    Layout.fillWidth: true
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: Qt.rgba(1, 1, 1, 0.08)
                    implicitHeight: evalCol.implicitHeight + 14

                    ColumnLayout {
                        id: evalCol
                        anchors.fill: parent
                        anchors.margins: 7
                        spacing: 6

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: "NFP EVALS (" + (hudState.evals.passing || 0) + "/" + (hudState.evals.total || 0) + " passing)"
                                color: hudState.colorTertiary
                                font.pixelSize: 10
                                font.bold: true
                                Layout.fillWidth: true
                            }
                            Button {
                                text: "Run Eval"
                                implicitHeight: 22
                                onClicked: hudState.runEvalHarness()
                                background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.18); border.width: 1; border.color: hudState.colorTertiary }
                                contentItem: Text { text: parent.text; color: hudState.colorTertiary; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            }
                        }

                        Text {
                            visible: (hudState.evals.latestScore || "") !== ""
                            text: hudState.evals.latestScore
                            color: hudState.colorMuted
                            font.pixelSize: 9
                            font.family: "JetBrainsMono Nerd Font"
                            Layout.fillWidth: true
                        }

                        Repeater {
                            model: (hudState.evals.items || [])
                            RowLayout {
                                required property var modelData
                                readonly property string st: String(modelData.state || modelData.status || "")
                                readonly property string lbl: (modelData.name && modelData.name !== modelData.id) ? (modelData.name) : (modelData.id || modelData.title || "")
                                Layout.fillWidth: true
                                spacing: 6
                                Text {
                                    text: st === "passing" ? "✓" : ((st === "in-progress" || st === "in_progress") ? "◐" : "✗")
                                    color: st === "passing" ? hudState.colorTertiary : ((st === "in-progress" || st === "in_progress") ? "#ffb300" : hudState.colorError)
                                    font.pixelSize: 10
                                    font.bold: true
                                }
                                Text {
                                    text: lbl
                                    color: hudState.colorText
                                    font.pixelSize: 9
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                            }
                        }
                    }
                }
            }
        }

        // ═══════════════════════════════════════════════════════════════
        // TAB 4: Fleet Services, Vitals, Disk/Approvals & Orb Containment
        // ═══════════════════════════════════════════════════════════════
        ScrollView {
            clip: true
            ColumnLayout {
                width: root.width - 8
                spacing: 8

                // Vitals summary strip
                Rectangle {
                    Layout.fillWidth: true
                    height: 52
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: Qt.rgba(1, 1, 1, 0.07)

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 8
                        Column {
                            Layout.fillWidth: true
                            Text { text: "CPU LOAD"; color: hudState.colorMuted; font.pixelSize: 9 }
                            Text { text: hudState.vitals.cpuPct + "%"; color: hudState.colorText; font.pixelSize: 14; font.family: "JetBrainsMono Nerd Font"; font.bold: true }
                        }
                        Column {
                            Layout.fillWidth: true
                            Text { text: "MEMORY"; color: hudState.colorMuted; font.pixelSize: 9 }
                            Text { text: hudState.vitals.ramUsedGb + " / " + hudState.vitals.ramTotalGb + "G"; color: hudState.colorText; font.pixelSize: 12; font.family: "JetBrainsMono Nerd Font"; font.bold: true }
                        }
                        Column {
                            Layout.fillWidth: true
                            Text { text: "DISK TEMP"; color: hudState.colorMuted; font.pixelSize: 9 }
                            Text {
                                text: (hudState.diskHealth.maxTempC || "--") + "C"
                                color: hudState.diskHealth.alerts > 0 ? hudState.colorError : hudState.colorTertiary
                                font.pixelSize: 14
                                font.family: "JetBrainsMono Nerd Font"
                                font.bold: true
                            }
                        }
                    }
                }

                // Orb Containment Controls
                Rectangle {
                    Layout.fillWidth: true
                    height: 54
                    radius: 6
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: Qt.rgba(1, 1, 1, 0.08)

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 8
                        Column {
                            Layout.fillWidth: true
                            Text { text: "ORB CONTAINMENT · " + hudState.orbMode.toUpperCase(); color: hudState.orbColor1; font.pixelSize: 11; font.bold: true }
                            Text {
                                text: "RPM " + hudState.currentSpeed.toFixed(2) + " · FX " + hudState.currentIntensity.toFixed(2)
                                color: hudState.colorMuted
                                font.pixelSize: 10
                                font.family: "JetBrainsMono Nerd Font"
                            }
                        }
                        Button {
                            text: "Cycle FX"
                            onClicked: hudState.cycleMode()
                        }
                    }
                }

                // Pending Approvals & SMART Health
                Rectangle {
                    visible: (hudState.approvals && hudState.approvals.length > 0) || (hudState.diskHealth.alerts > 0)
                    Layout.fillWidth: true
                    radius: 6
                    color: Qt.rgba(hudState.colorError.r, hudState.colorError.g, hudState.colorError.b, 0.12)
                    border.width: 1
                    border.color: hudState.colorError
                    implicitHeight: alertCol.implicitHeight + 12

                    ColumnLayout {
                        id: alertCol
                        anchors.fill: parent
                        anchors.margins: 6
                        spacing: 4
                        Text { text: "ALERTS & PENDING APPROVALS"; color: hudState.colorError; font.pixelSize: 9; font.bold: true }
                        Repeater {
                            model: hudState.diskHealth.unhealthy || []
                            Text {
                                required property var modelData
                                text: "SMART alert: " + modelData.device + " (" + modelData.tempC + "C)"
                                color: hudState.colorText
                                font.pixelSize: 10
                            }
                        }
                        Repeater {
                            model: hudState.approvals || []
                            Text {
                                required property var modelData
                                text: "⏳ " + (modelData.title || modelData.action || "Approval Request")
                                color: hudState.colorText
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }
                        }
                    }
                }

                // Fleet Service Probes
                Repeater {
                    model: hudState.services
                    Rectangle {
                        required property var modelData
                        Layout.fillWidth: true
                        height: 32
                        radius: 6
                        color: hudState.colorSurfaceLow
                        border.width: 1
                        border.color: Qt.rgba(1, 1, 1, 0.06)

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            Rectangle {
                                width: 8; height: 8; radius: 4
                                color: modelData.up ? hudState.colorTertiary : hudState.colorError
                            }
                            Text {
                                text: modelData.name
                                color: hudState.colorText
                                font.pixelSize: 11
                                Layout.fillWidth: true
                            }
                            Text {
                                text: modelData.up ? (":" + modelData.port + " · " + modelData.ms + "ms") : (":" + modelData.port + " · offline")
                                color: modelData.up ? hudState.colorMuted : hudState.colorError
                                font.pixelSize: 10
                                font.family: "JetBrainsMono Nerd Font"
                            }
                        }
                    }
                }
            }
        }
    }
}
