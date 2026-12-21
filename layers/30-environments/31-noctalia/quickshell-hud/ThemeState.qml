import QtQuick
import Quickshell
import Quickshell.Io

QtObject {
    id: root

    property string stateBin: "nfp-hud-state"
    property string sfxPlayerBin: "pw-play"
    property string sfxDir: Quickshell.shellDir + "/sfx"
    property string shaderUrl: Qt.resolvedUrl("shaders/gyro_orb.frag.qsb")

    // Drawer & navigation state
    property bool leftOpen: false
    property bool rightOpen: false
    property int leftTab: 0
    property int rightTab: 0
    property bool sfxEnabled: true

    // Live telemetry & theme palette
    property color colorPrimary: "#82aaff"
    property color colorSecondary: "#c792ea"
    property color colorTertiary: "#7fdbca"
    property color colorSurface: "#12151c"
    property color colorSurfaceLow: "#0c0e13"
    property color colorError: "#ff5370"
    property color colorText: "#e6eaf2"
    property color colorMuted: "#9aa5be"

    // Orb dynamics driven by telemetry + smooth continuous phase integration
    property string manualModeOverride: ""
    property string orbMode: "nominal"
    property string orbLabel: "NOMINAL"
    property real targetSpeed: 0.65
    property real currentSpeed: 0.65
    property real targetIntensity: 0.85
    property real currentIntensity: 0.85
    property color orbColor1: colorPrimary
    property color orbColor2: colorSecondary

    property real elapsedTime: 0.0
    property real angle1: 0.0
    property real angle2: 0.8
    property real angle3: 1.7

    // Data models
    property var vitals: ({ cpuPct: 0, ramPct: 0, ramUsedGb: 0, ramTotalGb: 0 })
    property var diskHealth: ({ alerts: 0, maxTempC: 0, unhealthy: [] })
    property var services: []
    property var approvals: []
    property var todos: []
    property var todoSections: ["Erik", "Ideas"]
    property int openTodoCount: 0
    property int activeTodoCount: 0
    property int blockedTodoCount: 0
    property int activeAgentCount: 0
    property int requestCount: 0
    property string selectedTaskKey: ""
    property int lastCompletedLine: -1
    property string lastCompletedTitle: ""
    property string taskChatDraft: ""
    property bool taskChatBusy: false
    property var timers: []
    property var ntfyFeed: []
    property var gladosAlerts: []
    property var matrix: ({ up: false, url: "http://127.0.0.1:8008", domain: "matrix.lovelain.lol", elementUrl: "https://element.lovelain.lol", loggedIn: false, userId: "@t0psh31f:matrix.lovelain.lol", activeBridgeCount: 0, bridges: [], rooms: [], roomCount: 0, unreadCount: 0 })
    property string matrixRoomId: ""
    property string matrixRoomName: ""
    property string matrixRoomPlatform: "matrix"
    property var matrixRoomMessages: []
    property bool matrixBusy: false
    property string matrixDraft: ""
    property string matrixStatusMessage: ""
    property var nostrNotes: []
    property bool recording: false
    property var agy: ({ ok: false, plan: "", buckets: [] })
    property var routerUsage: ({ requests: 0, promptTokens: 0, completionTokens: 0, cachedTokens: 0, costUsd: 0, omniCalls: 0, providers: [] })
    property var langfuse: ({ up: false, url: "http://127.0.0.1:3005", traces: 0, observations: 0, tokens: 0, costUsd: 0 })
    property var evals: ({ passing: 0, inProgress: 0, failing: 0, total: 0, items: [], latestScore: "" })
    property var collabHistory: []
    property var projectNotes: []
    property var rag: ({ up: false, url: "http://127.0.0.1:8010", embedModel: "", docCount: 0, chunkCount: 0, documents: [], tags: [], frequentQueries: [], workers: ({ brainService: "unknown", brainWatcher: "unknown", honchoDeriver: "unknown", watcherActivity: "", recentEvents: [] }), queue: [], activeJobCount: 0 })

    // Interactive composer / action states
    property string chatReply: ""
    property bool chatBusy: false
    property bool todoBusy: false
    property string todoStatusMessage: ""
    property string thoughtDraft: ""
    property string collabDraft: ""
    property string dictateTarget: "thought"
    property bool dictateBusy: false
    property bool collabBusy: false
    property int collabContextLine: -1
    property string collabContextLabel: ""
    property string ragQuestionDraft: ""
    property string ragAnswer: ""
    property var ragSources: []
    property bool ragBusy: false
    property string ragStatusMessage: ""

    Behavior on currentSpeed {
        NumberAnimation { duration: 900; easing.type: Easing.InOutQuad }
    }
    Behavior on currentIntensity {
        NumberAnimation { duration: 750; easing.type: Easing.InOutQuad }
    }
    Behavior on orbColor1 {
        ColorAnimation { duration: 600 }
    }
    Behavior on orbColor2 {
        ColorAnimation { duration: 600 }
    }

    // Throttled 20 FPS orb animation timer (replaces 120Hz FrameAnimation that burned ~20% CPU + NVIDIA buffers)
    property Timer frameDriver: Timer {
        interval: 50
        running: true
        repeat: true
        onTriggered: {
            const dt = 0.05;
            root.elapsedTime += dt;
            root.angle1 += dt * root.currentSpeed * 0.95;
            root.angle2 += dt * root.currentSpeed * 1.42;
            root.angle3 += dt * root.currentSpeed * 2.15;
        }
    }

    // Adaptive polling: 5s when a drawer is open, 20s when both drawers are closed
    property Timer pollTimer: Timer {
        interval: (root.leftOpen || root.rightOpen) ? 5000 : 20000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: root.refresh()
    }

    property var _snapCache: ({})
    property int _snapCount: 0

    property Process pollProc: Process {
        command: [root.stateBin]
        stdout: StdioCollector {
            onStreamFinished: root.applySnapshot(this.text)
        }
    }

    property Process todoProc: Process {
        stdout: StdioCollector {
            onStreamFinished: {
                root.todoBusy = false;
                try {
                    const res = JSON.parse(this.text);
                    if (res.taskKey) {
                        root.selectedTaskKey = res.taskKey;
                    }
                    if (res.notePath) {
                        root.todoStatusMessage = "Saved note: " + res.notePath.split("/").pop();
                    } else if (res.status === "done" && res.line !== undefined) {
                        root.lastCompletedLine = res.line;
                        root.lastCompletedTitle = res.text || "Task";
                        root.todoStatusMessage = "Completed task (tap Undo if accidental)";
                    } else if (res.in !== undefined && res.ok) {
                        root.todoStatusMessage = "GLaDOS reminder set in " + res.in;
                    } else if (res.section && res.ok) {
                        root.todoStatusMessage = "Assigned to " + res.section;
                    } else if (res.count !== undefined) {
                        root.todoStatusMessage = "Added " + res.count + " item(s)";
                    } else if (res.steps && res.steps.length) {
                        root.todoStatusMessage = "Added " + res.steps.length + " steps";
                    } else if (res.error) {
                        root.todoStatusMessage = res.error;
                    } else if (res.breakdown && res.breakdown.error) {
                        root.todoStatusMessage = res.breakdown.error;
                    }
                } catch (e) {
                    // ignore
                }
                root.refresh();
            }
        }
    }

    property Process dictateProc: Process {
        stdout: StdioCollector {
            onStreamFinished: {
                root.dictateBusy = false;
                try {
                    const res = JSON.parse(this.text);
                    if (res.recording !== undefined)
                        root.recording = !!res.recording;
                    if (res.text && res.text.trim()) {
                        const spoken = res.text.trim();
                        if (root.dictateTarget === "collab") {
                            root.collabDraft = (root.collabDraft ? root.collabDraft + " " : "") + spoken;
                        } else if (root.dictateTarget === "rag") {
                            root.ragQuestionDraft = (root.ragQuestionDraft ? root.ragQuestionDraft + " " : "") + spoken;
                        } else if (root.dictateTarget === "task") {
                            root.taskChatDraft = (root.taskChatDraft ? root.taskChatDraft + " " : "") + spoken;
                        } else if (root.dictateTarget === "matrix") {
                            root.matrixDraft = (root.matrixDraft ? root.matrixDraft + " " : "") + spoken;
                        } else {
                            root.thoughtDraft = (root.thoughtDraft ? root.thoughtDraft + " " : "") + spoken;
                        }
                        root.todoStatusMessage = "Transcribed: \"" + spoken.slice(0, 42) + (spoken.length > 42 ? "..." : "") + "\"";
                    } else if (res.error) {
                        root.todoStatusMessage = res.error;
                    }
                } catch (e) {
                    root.todoStatusMessage = "Dictation error";
                }
                root.refresh();
            }
        }
    }

    property Process collabProc: Process {
        stdout: StdioCollector {
            onStreamFinished: {
                root.collabBusy = false;
                try {
                    const res = JSON.parse(this.text);
                    if (res.history)
                        root.collabHistory = res.history;
                    if (res.reply)
                        root.chatReply = res.reply;
                    if (res.path)
                        root.todoStatusMessage = "Saved note: " + res.path.split("/").pop();
                } catch (e) {
                    // ignore
                }
                root.refresh();
            }
        }
    }

    property Process ragProc: Process {
        stdout: StdioCollector {
            onStreamFinished: {
                root.ragBusy = false;
                try {
                    const res = JSON.parse(this.text);
                    if (res.answer !== undefined)
                        root.ragAnswer = res.answer || "(no answer)";
                    if (res.sources)
                        root.ragSources = res.sources;
                    if (res.message)
                        root.ragStatusMessage = res.message;
                    else if (res.job && res.job.detail)
                        root.ragStatusMessage = res.job.target + ": " + res.job.detail;
                    else if (res.error)
                        root.ragStatusMessage = res.error;
                } catch (e) {
                    root.ragStatusMessage = this.text.trim();
                }
                root.refresh();
            }
        }
    }

    property Process matrixProc: Process {
        stdout: StdioCollector {
            onStreamFinished: {
                root.matrixBusy = false;
                try {
                    const res = JSON.parse(this.text);
                    if (res.messages) {
                        root.matrixRoomMessages = res.messages;
                    }
                    if (res.roomId && res.name) {
                        root.matrixRoomId = res.roomId;
                        root.matrixRoomName = res.name;
                        if (res.platform)
                            root.matrixRoomPlatform = res.platform;
                        root.loadMatrixMessages(res.roomId);
                    } else if (res.eventId && root.matrixRoomId) {
                        root.loadMatrixMessages(root.matrixRoomId);
                    } else if (res.userId) {
                        root.matrixStatusMessage = "Connected as " + res.userId;
                    } else if (res.error) {
                        root.matrixStatusMessage = res.error;
                    }
                } catch (e) {
                    // ignore
                }
                root.refresh();
            }
        }
    }

    property Process taskChatProc: Process {
        stdout: StdioCollector {
            onStreamFinished: {
                root.taskChatBusy = false;
                try {
                    const res = JSON.parse(this.text);
                    if (res.error)
                        root.todoStatusMessage = res.error;
                } catch (e) {
                    // ignore
                }
                root.refresh();
            }
        }
    }

    property Process utilProc: Process {
        stdout: StdioCollector {
            onStreamFinished: root.refresh()
        }
    }

    property Process chatProc: Process {
        stdout: StdioCollector {
            onStreamFinished: {
                root.chatBusy = false;
                try {
                    const res = JSON.parse(this.text);
                    root.chatReply = res.reply || "(no reply)";
                } catch (e) {
                    root.chatReply = this.text.trim();
                }
            }
        }
    }

    property Process sfxProc: Process {}

    function playSfx(filename) {
        if (!sfxEnabled)
            return;
        sfxProc.command = [sfxPlayerBin, sfxDir + "/" + filename];
        sfxProc.running = true;
    }

    function refresh() {
        if (!pollProc.running)
            pollProc.running = true;
    }

    function toggleLeft() {
        leftOpen = !leftOpen;
        playSfx(leftOpen ? "drawer_open.wav" : "drawer_close.wav");
        if (leftOpen)
            refresh();
    }

    function toggleRight() {
        rightOpen = !rightOpen;
        playSfx(rightOpen ? "drawer_open.wav" : "drawer_close.wav");
        if (rightOpen)
            refresh();
    }

    function toggleBoth() {
        const nextState = !(leftOpen && rightOpen);
        leftOpen = nextState;
        rightOpen = nextState;
        playSfx(nextState ? "drawer_open.wav" : "drawer_close.wav");
        if (nextState)
            refresh();
    }

    function setLeftTab(idx) {
        if (leftTab !== idx) {
            leftTab = idx;
            playSfx("tab_click.wav");
        }
    }

    function setRightTab(idx) {
        if (rightTab !== idx) {
            rightTab = idx;
            playSfx("tab_click.wav");
        }
    }

    function cycleMode() {
        const order = ["", "busy", "approval", "critical"];
        const idx = order.indexOf(manualModeOverride);
        manualModeOverride = order[(idx + 1) % order.length];
        playSfx("orb_pulse.wav");
        applyModeColors();
    }

    function toggleTodo(lineNum) {
        playSfx("tab_click.wav");
        todoProc.command = [stateBin, "--toggle-todo", String(lineNum)];
        todoProc.running = true;
    }

    function undoLastComplete() {
        if (lastCompletedLine < 0)
            return;
        const ln = lastCompletedLine;
        lastCompletedLine = -1;
        lastCompletedTitle = "";
        todoStatusMessage = "";
        toggleTodo(ln);
    }

    function cycleTodo(lineNum) {
        playSfx("tab_click.wav");
        todoProc.command = [stateBin, "--cycle-todo", String(lineNum)];
        todoProc.running = true;
    }

    function setTodoStatus(lineNum, statusStr) {
        playSfx("tab_click.wav");
        todoBusy = true;
        todoProc.command = [stateBin, "--set-status", String(lineNum), statusStr];
        todoProc.running = true;
    }

    function reassignTodo(lineNum, toSection) {
        if (todoBusy)
            return;
        todoBusy = true;
        todoStatusMessage = "Assigning to " + toSection + "...";
        playSfx("orb_pulse.wav");
        todoProc.command = [stateBin, "--reassign-todo", String(lineNum), "--to-section", toSection];
        todoProc.running = true;
    }

    function editTodoItem(lineNum, newText, newProject) {
        const clean = newText.trim();
        if (!clean || todoBusy)
            return;
        todoBusy = true;
        todoStatusMessage = "Updating task...";
        playSfx("tab_click.wav");
        const cmd = [stateBin, "--edit-todo", String(lineNum), "--text", clean];
        if (newProject && newProject.trim()) {
            cmd.push("--project");
            cmd.push(newProject.trim());
        }
        todoProc.command = cmd;
        todoProc.running = true;
    }

    function commentTodo(lineNum, commentText, isBlocked, reasonText, unblockText, unblockNow) {
        if (todoBusy)
            return;
        todoBusy = true;
        todoStatusMessage = unblockNow ? "Unblocking & resuming..." : (isBlocked ? "Flagging blocker..." : "Saving comment...");
        playSfx("tab_click.wav");
        const cmd = [stateBin, "--comment-todo", String(lineNum), "--comment", commentText || ""];
        if (isBlocked)
            cmd.push("--blocked");
        if (unblockNow)
            cmd.push("--unblock-now");
        if (reasonText && reasonText.trim()) {
            cmd.push("--reason");
            cmd.push(reasonText.trim());
        }
        if (unblockText && unblockText.trim()) {
            cmd.push("--unblock-action");
            cmd.push(unblockText.trim());
        }
        todoProc.command = cmd;
        todoProc.running = true;
    }

    function sendTaskChat(lineNum, prompt) {
        const clean = prompt.trim();
        if (!clean || taskChatBusy)
            return;
        taskChatBusy = true;
        playSfx("orb_pulse.wav");
        taskChatProc.command = [stateBin, "--task-chat", String(lineNum), "--prompt", clean];
        taskChatProc.running = true;
    }

    function scheduleReminder(lineNum, whenStr) {
        if (todoBusy)
            return;
        todoBusy = true;
        todoStatusMessage = "Scheduling GLaDOS reminder...";
        playSfx("orb_pulse.wav");
        todoProc.command = [stateBin, "--remind-todo", String(lineNum), "--when", whenStr || "15m"];
        todoProc.running = true;
    }

    function triggerGladosAlert(lineNum, title, issue, action, isBlocked) {
        playSfx("orb_pulse.wav");
        const cmd = [stateBin, "--glados-alert", "--alert-title", title || "Task Alert", "--alert-issue", issue || "Attention requested."];
        if (action && action.trim()) {
            cmd.push("--alert-action");
            cmd.push(action.trim());
        }
        if (lineNum >= 0) {
            cmd.push("--alert-line");
            cmd.push(String(lineNum));
        }
        if (isBlocked)
            cmd.push("--blocked");
        utilProc.command = cmd;
        utilProc.running = true;
    }

    function selectedTask() {
        if (!selectedTaskKey)
            return null;
        const list = todos || [];
        for (let i = 0; i < list.length; i++) {
            if (list[i].taskKey === selectedTaskKey)
                return list[i];
        }
        return null;
    }

    function addTodo(text, section, autoBreak) {
        const clean = text.trim();
        if (!clean || todoBusy)
            return;
        todoBusy = true;
        todoStatusMessage = autoBreak ? "Creating & planning steps..." : "Adding task...";
        playSfx("orb_pulse.wav");
        const cmd = [stateBin, "--add-todo", clean, "--section", section || "Erik"];
        if (autoBreak)
            cmd.push("--auto-break");
        todoProc.command = cmd;
        todoProc.running = true;
    }

    function addSubtask(parentLine, text) {
        const clean = text.trim();
        if (!clean || todoBusy)
            return;
        todoBusy = true;
        todoStatusMessage = "Adding step...";
        playSfx("tab_click.wav");
        todoProc.command = [stateBin, "--add-subtask", clean, "--parent-line", String(parentLine)];
        todoProc.running = true;
    }

    function breakDownTask(lineNum) {
        if (todoBusy)
            return;
        todoBusy = true;
        todoStatusMessage = "AI breaking down steps...";
        playSfx("orb_pulse.wav");
        todoProc.command = [stateBin, "--break-down", String(lineNum)];
        todoProc.running = true;
    }

    function breakdownThought(text, section, mode) {
        const clean = text.trim();
        if (!clean || todoBusy)
            return;
        todoBusy = true;
        todoStatusMessage = mode === "note" ? "Distilling into EverOS note..." : "Converting thought into actionable steps...";
        playSfx("orb_pulse.wav");
        todoProc.command = [stateBin, "--breakdown-thought", clean, "--section", section || "Erik", "--mode", mode || "todos"];
        todoProc.running = true;
    }

    function toggleDictation(targetField) {
        if (dictateBusy)
            return;
        dictateTarget = targetField || "thought";
        dictateBusy = true;
        playSfx("orb_pulse.wav");
        if (recording) {
            todoStatusMessage = "Transcribing audio (Whisper)...";
            dictateProc.command = [stateBin, "--dictate-stop"];
        } else {
            recording = true;
            todoStatusMessage = "Listening... tap Stop when finished";
            dictateProc.command = [stateBin, "--dictate-start"];
        }
        dictateProc.running = true;
    }

    function sendCollab(prompt) {
        const clean = prompt.trim();
        if (!clean || collabBusy)
            return;
        collabBusy = true;
        playSfx("orb_pulse.wav");
        const cmd = [stateBin, "--collab", clean];
        if (collabContextLine >= 0) {
            cmd.push("--context-line");
            cmd.push(String(collabContextLine));
        }
        collabProc.command = cmd;
        collabProc.running = true;
    }

    function resetCollab() {
        if (collabBusy)
            return;
        collabBusy = true;
        collabContextLine = -1;
        collabContextLabel = "";
        collabProc.command = [stateBin, "--collab-reset"];
        collabProc.running = true;
    }

    function saveNote(title, body) {
        const clean = body.trim();
        if (!clean || collabBusy)
            return;
        collabBusy = true;
        playSfx("tab_click.wav");
        collabProc.command = [stateBin, "--save-note", clean, "--note-title", title || "HUD Note"];
        collabProc.running = true;
    }

    function askRag(question) {
        const clean = question.trim();
        if (!clean || ragBusy)
            return;
        ragBusy = true;
        ragStatusMessage = "Querying Brain RAG...";
        playSfx("orb_pulse.wav");
        ragProc.command = [stateBin, "--rag-ask", clean];
        ragProc.running = true;
    }

    function rememberInRag(text, source, tagsCsv) {
        const clean = text.trim();
        if (!clean || ragBusy)
            return;
        ragBusy = true;
        ragStatusMessage = "Embedding & indexing note...";
        playSfx("orb_pulse.wav");
        const cmd = [stateBin, "--rag-remember", clean];
        if (source && source.trim()) {
            cmd.push("--rag-source");
            cmd.push(source.trim());
        }
        if (tagsCsv && tagsCsv.trim()) {
            cmd.push("--rag-tags");
            cmd.push(tagsCsv.trim());
        }
        ragProc.command = cmd;
        ragProc.running = true;
    }

    function ingestRagPath(pathStr) {
        const clean = pathStr.trim();
        if (!clean || ragBusy)
            return;
        ragBusy = true;
        ragStatusMessage = "Ingesting path into Brain...";
        playSfx("orb_pulse.wav");
        ragProc.command = [stateBin, "--rag-ingest", clean];
        ragProc.running = true;
    }

    function openExternalUrl(url) {
        if (!url)
            return;
        playSfx("tab_click.wav");
        utilProc.command = [stateBin, "--open-url", url];
        utilProc.running = true;
    }

    function loginMatrix(user, secret) {
        if (matrixBusy)
            return;
        matrixBusy = true;
        matrixStatusMessage = "Signing into Matrix...";
        playSfx("orb_pulse.wav");
        matrixProc.command = [stateBin, "--matrix-login", user || "t0psh31f", secret || ""];
        matrixProc.running = true;
    }

    function logoutMatrix() {
        matrixRoomId = "";
        matrixRoomMessages = [];
        matrixStatusMessage = "";
        playSfx("tab_click.wav");
        matrixProc.command = [stateBin, "--matrix-logout"];
        matrixProc.running = true;
    }

    function syncMatrixNow() {
        if (matrixBusy)
            return;
        matrixBusy = true;
        playSfx("tab_click.wav");
        matrixProc.command = [stateBin, "--matrix-sync"];
        matrixProc.running = true;
    }

    function loadMatrixMessages(roomId) {
        if (!roomId)
            return;
        matrixBusy = true;
        matrixProc.command = [stateBin, "--matrix-room", roomId];
        matrixProc.running = true;
    }

    function openMatrixRoom(roomObj) {
        if (!roomObj || !roomObj.roomId)
            return;
        playSfx("tab_click.wav");
        matrixRoomId = roomObj.roomId;
        matrixRoomName = roomObj.name || roomObj.roomId;
        matrixRoomPlatform = roomObj.platform || "matrix";
        matrixRoomMessages = [];
        loadMatrixMessages(roomObj.roomId);
    }

    function sendMatrixMessage(msg) {
        const clean = msg.trim();
        if (!clean || !matrixRoomId || matrixBusy)
            return;
        matrixBusy = true;
        playSfx("orb_pulse.wav");
        matrixProc.command = [stateBin, "--matrix-send", matrixRoomId, "--message", clean];
        matrixProc.running = true;
    }

    function openBridgeDm(bridgeId) {
        if (!bridgeId || matrixBusy)
            return;
        matrixBusy = true;
        matrixStatusMessage = "Opening " + bridgeId + " bridge control DM...";
        playSfx("tab_click.wav");
        matrixProc.command = [stateBin, "--matrix-dm-bridge", bridgeId];
        matrixProc.running = true;
    }

    function runEvalHarness() {
        playSfx("orb_pulse.wav");
        utilProc.command = [stateBin, "--run-eval"];
        utilProc.running = true;
    }

    function sendChat(prompt) {
        const clean = prompt.trim();
        if (!clean || chatBusy)
            return;
        chatBusy = true;
        chatReply = "Dispatching to ExtremeRouter...";
        playSfx("orb_pulse.wav");
        chatProc.command = [stateBin, "--chat", clean];
        chatProc.running = true;
    }

    function applyModeColors() {
        const activeMode = manualModeOverride !== "" ? manualModeOverride : orbMode;
        if (activeMode === "critical") {
            targetSpeed = 2.9;
            targetIntensity = 1.75;
            orbColor1 = "#ff4d5a";
            orbColor2 = "#ff9f43";
            if (manualModeOverride !== "")
                orbLabel = "PREVIEW: CRITICAL";
        } else if (activeMode === "approval") {
            targetSpeed = 2.25;
            targetIntensity = 1.50;
            orbColor1 = "#ffb300";
            orbColor2 = "#ffe082";
            if (manualModeOverride !== "")
                orbLabel = "PREVIEW: APPROVAL";
        } else if (activeMode === "busy") {
            targetSpeed = 1.45;
            targetIntensity = 1.25;
            orbColor1 = colorPrimary;
            orbColor2 = colorTertiary;
            if (manualModeOverride !== "")
                orbLabel = "PREVIEW: ACTIVE";
        } else {
            orbColor1 = colorPrimary;
            orbColor2 = colorSecondary;
        }
        currentSpeed = targetSpeed;
        currentIntensity = targetIntensity;
    }

    function _changed(key, val) {
        const s = JSON.stringify(val);
        if (_snapCache[key] === s)
            return false;
        _snapCache[key] = s;
        return true;
    }

    function applySnapshot(raw) {
        if (!raw || !raw.trim())
            return;
        if (_snapCache.__raw === raw)
            return;
        _snapCache.__raw = raw;
        try {
            const d = JSON.parse(raw);
            if (d.colors && _changed("colors", d.colors)) {
                if (d.colors.primary) colorPrimary = d.colors.primary;
                if (d.colors.secondary) colorSecondary = d.colors.secondary;
                if (d.colors.tertiary) colorTertiary = d.colors.tertiary;
                if (d.colors.surface) colorSurface = d.colors.surface;
                if (d.colors.surface_lowest) colorSurfaceLow = d.colors.surface_lowest;
                if (d.colors.error) colorError = d.colors.error;
            }
            if (d.vitals && _changed("vitals", d.vitals)) vitals = d.vitals;
            if (d.disk && _changed("disk", d.disk)) diskHealth = d.disk;
            if (d.services && _changed("services", d.services)) services = d.services;
            if (d.approvals && _changed("approvals", d.approvals)) approvals = d.approvals;
            if (d.todos && _changed("todos", d.todos)) todos = d.todos;
            if (d.todoSections && d.todoSections.length && _changed("todoSections", d.todoSections)) todoSections = d.todoSections;
            if (d.openTodoCount !== undefined && openTodoCount !== d.openTodoCount) openTodoCount = d.openTodoCount;
            if (d.activeTodoCount !== undefined && activeTodoCount !== d.activeTodoCount) activeTodoCount = d.activeTodoCount;
            if (d.blockedTodoCount !== undefined && blockedTodoCount !== d.blockedTodoCount) blockedTodoCount = d.blockedTodoCount;
            if (d.activeAgentCount !== undefined && activeAgentCount !== d.activeAgentCount) activeAgentCount = d.activeAgentCount;
            if (d.requestCount !== undefined && requestCount !== d.requestCount) requestCount = d.requestCount;
            if (d.timers && _changed("timers", d.timers)) timers = d.timers;
            if (d.ntfyFeed && _changed("ntfyFeed", d.ntfyFeed)) ntfyFeed = d.ntfyFeed;
            if (d.gladosAlerts && _changed("gladosAlerts", d.gladosAlerts)) gladosAlerts = d.gladosAlerts;
            if (d.matrix && _changed("matrix", d.matrix)) matrix = d.matrix;
            if (d.nostrNotes && _changed("nostrNotes", d.nostrNotes)) nostrNotes = d.nostrNotes;
            if (d.recording !== undefined && recording !== !!d.recording) recording = !!d.recording;
            if (d.agy && _changed("agy", d.agy)) agy = d.agy;
            if (d.routerUsage && _changed("routerUsage", d.routerUsage)) routerUsage = d.routerUsage;
            if (d.langfuse && _changed("langfuse", d.langfuse)) langfuse = d.langfuse;
            if (d.evals && _changed("evals", d.evals)) evals = d.evals;
            if (d.collabHistory && !collabBusy && _changed("collabHistory", d.collabHistory)) collabHistory = d.collabHistory;
            if (d.projectNotes && _changed("projectNotes", d.projectNotes)) projectNotes = d.projectNotes;
            if (d.rag && _changed("rag", d.rag)) rag = d.rag;

            if (d.orb && _changed("orb", d.orb)) {
                orbMode = d.orb.mode || "nominal";
                if (manualModeOverride === "") {
                    orbLabel = d.orb.label || "NOMINAL";
                    targetSpeed = d.orb.rpmSpeed || 0.65;
                    targetIntensity = d.orb.fxIntensity || 0.85;
                    orbColor1 = d.orb.primaryHex || colorPrimary;
                    orbColor2 = d.orb.secondaryHex || colorSecondary;
                    currentSpeed = targetSpeed;
                    currentIntensity = targetIntensity;
                } else {
                    applyModeColors();
                }
            }
            _snapCount = (_snapCount + 1) % 15;
            if (_snapCount === 0 && typeof gc === "function")
                gc();
        } catch (e) {
            // Keep prior state on transient parse error
        }
    }
}
