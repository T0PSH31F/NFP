import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: root

    property string stateFile: Quickshell.env("STARVOX_STATE_FILE") || "/run/user/1000/starvox-channel-state.json"
    property string cancelFile: Quickshell.env("STARVOX_CANCEL_FILE") || "/run/user/1000/starvox-channel.cancel"
    property string sendFile: Quickshell.env("STARVOX_SEND_FILE") || "/run/user/1000/starvox-channel.send"

    property string phase: "listening"
    property string personaName: "GLaDOS"
    property int turn: 1
    property real remainingSec: 10.0
    property real windowSec: 10.0
    property real levelPct: 0.0
    property bool isRecording: true
    property bool aecActive: false
    property int duckedCount: 0
    property string subtitle: "Speak now to reply, or click Cancel to close."
    property string contextLine: ""
    property bool pulseOn: true

    function applyState(rawText) {
        if (!rawText || !rawText.trim())
            return;
        try {
            const st = JSON.parse(rawText);
            phase = st.state || "listening";
            personaName = st.persona_name || st.persona || "Starvox-64";
            turn = Number(st.turn || 1);
            remainingSec = Math.max(0, Number(st.remaining_s ?? 0));
            windowSec = Math.max(1, Number(st.window_s ?? 10));
            levelPct = Math.max(0, Math.min(100, Number(st.level_pct ?? 0)));
            isRecording = Boolean(st.recording);
            aecActive = Boolean(st.aec_active);
            duckedCount = Number(st.ducked_count || 0);
            subtitle = st.status_line || "";
            if (st.last_user && (phase === "transcribing" || phase === "thinking")) {
                contextLine = "You: " + st.last_user;
            } else if (st.last_reply && phase === "speaking") {
                contextLine = personaName + ": " + st.last_reply;
            } else if (st.last_reply && turn > 1) {
                contextLine = personaName + ": " + st.last_reply;
            } else if (st.context) {
                contextLine = st.context;
            }
            if (phase === "closed") {
                Qt.quit();
            }
        } catch (e) {
            // Ignore transient partial write
        }
    }

    Process {
        id: readStateProc
        command: ["cat", root.stateFile]
        stdout: StdioCollector {
            onStreamFinished: root.applyState(this.text)
        }
    }

    Process {
        id: cancelProc
        command: ["touch", root.cancelFile]
        onExited: Qt.quit()
    }

    Process {
        id: sendProc
        command: ["touch", root.sendFile]
    }

    Timer {
        interval: 110
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: {
            if (!readStateProc.running)
                readStateProc.running = true;
        }
    }

    Timer {
        interval: 520
        running: true
        repeat: true
        onTriggered: root.pulseOn = !root.pulseOn
    }

    function accentColor() {
        if (phase === "recording") return "#3fb950";
        if (phase === "listening") return "#f85149";
        if (phase === "speaking") return "#58a6ff";
        return "#d29922";
    }

    function badgeLabel() {
        if (phase === "recording") return "HEARING YOU";
        if (phase === "listening") return "REC · " + remainingSec.toFixed(1) + "s";
        if (phase === "transcribing") return "TRANSCRIBING";
        if (phase === "thinking") return "THINKING";
        if (phase === "speaking") return "SPEAKING";
        return "ACTIVE";
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: popupWin
            required property var modelData
            screen: modelData

            anchors.top: true
            margins.top: 20
            implicitWidth: 460
            implicitHeight: 138
            color: "transparent"
            exclusionMode: ExclusionMode.Ignore

            WlrLayershell.namespace: "starvox-response-channel"
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

            mask: Region {
                item: card
            }

            Rectangle {
                id: card
                anchors.centerIn: parent
                width: 448
                height: 126
                radius: 12
                color: "#ec11161f"
                border.width: 1.5
                border.color: root.accentColor()

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 12
                    spacing: 7

                    // Top row: pulsing dot + Persona/Status + Action buttons
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8

                        Rectangle {
                            width: 11
                            height: 11
                            radius: 6
                            color: root.accentColor()
                            opacity: root.isRecording ? (root.pulseOn ? 1.0 : 0.35) : 0.9
                            Behavior on opacity { NumberAnimation { duration: 240 } }
                        }

                        Text {
                            text: root.personaName + " · Voice Channel" + (root.turn > 1 ? " (Turn " + root.turn + ")" : "")
                            color: "#e6edf3"
                            font.pixelSize: 13
                            font.bold: true
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }

                        Rectangle {
                            radius: 999
                            color: "#222b38"
                            border.width: 1
                            border.color: root.accentColor()
                            implicitWidth: badgeTxt.implicitWidth + 14
                            implicitHeight: 22

                            Text {
                                id: badgeTxt
                                anchors.centerIn: parent
                                text: root.badgeLabel()
                                color: root.accentColor()
                                font.pixelSize: 11
                                font.bold: true
                                font.family: "monospace"
                            }
                        }

                        // Send Now button (visible while actively recording speech)
                        Rectangle {
                            visible: root.phase === "recording"
                            radius: 6
                            color: sendMa.containsMouse ? "#2ea043" : "#1f6f32"
                            border.width: 1
                            border.color: "#3fb950"
                            implicitWidth: 54
                            implicitHeight: 24

                            Text {
                                anchors.centerIn: parent
                                text: "Send"
                                color: "#ffffff"
                                font.pixelSize: 11
                                font.bold: true
                            }

                            MouseArea {
                                id: sendMa
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (!sendProc.running) sendProc.running = true;
                                }
                            }
                        }

                        // Cancel / Close Channel button (always available)
                        Rectangle {
                            radius: 6
                            color: cancelMa.containsMouse ? "#da3633" : "#3a1b20"
                            border.width: 1
                            border.color: "#f85149"
                            implicitWidth: 64
                            implicitHeight: 24

                            Text {
                                anchors.centerIn: parent
                                text: "Cancel"
                                color: cancelMa.containsMouse ? "#ffffff" : "#ffb4b0"
                                font.pixelSize: 11
                                font.bold: true
                            }

                            MouseArea {
                                id: cancelMa
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (!cancelProc.running) cancelProc.running = true;
                                }
                            }
                        }
                    }

                    // Middle row: Status + Live Mic Amplitude Meter
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10

                        Text {
                            text: root.subtitle || (root.isRecording ? "Microphone live — speak to reply" : "Processing...")
                            color: "#9aa8ba"
                            font.pixelSize: 12
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }

                        // Real-time mic input meter
                        Rectangle {
                            visible: root.isRecording
                            width: 96
                            height: 8
                            radius: 4
                            color: "#1e2633"
                            border.width: 1
                            border.color: "#2d3748"

                            Rectangle {
                                anchors.left: parent.left
                                anchors.top: parent.top
                                anchors.bottom: parent.bottom
                                width: Math.max(4, parent.width * (root.levelPct / 100.0))
                                radius: 4
                                color: root.phase === "recording" ? "#3fb950" : "#58a6ff"
                                Behavior on width { NumberAnimation { duration: 85 } }
                            }
                        }
                    }

                    // Context / Transcript snippet + AEC/Ducking pills
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        Text {
                            Layout.fillWidth: true
                            text: root.contextLine
                            visible: root.contextLine.length > 0
                            color: "#c9d4e3"
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            maximumLineCount: 1
                        }

                        Rectangle {
                            visible: root.aecActive
                            radius: 999
                            color: "#1b2838"
                            border.width: 1
                            border.color: "#3fb950"
                            implicitWidth: aecTxt.implicitWidth + 10
                            implicitHeight: 17

                            Text {
                                id: aecTxt
                                anchors.centerIn: parent
                                text: "AEC+NS"
                                color: "#3fb950"
                                font.pixelSize: 9
                                font.bold: true
                                font.family: "monospace"
                            }
                        }

                        Rectangle {
                            visible: root.duckedCount > 0
                            radius: 999
                            color: "#2a2315"
                            border.width: 1
                            border.color: "#d29922"
                            implicitWidth: duckTxt.implicitWidth + 10
                            implicitHeight: 17

                            Text {
                                id: duckTxt
                                anchors.centerIn: parent
                                text: "DUCK×" + root.duckedCount
                                color: "#d29922"
                                font.pixelSize: 9
                                font.bold: true
                                font.family: "monospace"
                            }
                        }
                    }

                    // Bottom countdown progress bar (visible during listening window)
                    Rectangle {
                        Layout.fillWidth: true
                        height: 4
                        radius: 2
                        color: "#1e2633"

                        Rectangle {
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            radius: 2
                            color: root.accentColor()
                            width: root.phase === "listening"
                                ? parent.width * Math.max(0, Math.min(1, root.remainingSec / root.windowSec))
                                : parent.width
                            Behavior on width { NumberAnimation { duration: 100 } }
                        }
                    }
                }
            }
        }
    }
}
