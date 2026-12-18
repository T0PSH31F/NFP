import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell.Services.Mpris

ColumnLayout {
    id: root
    required property var hudState
    spacing: 8

    readonly property var tabs: ["Channels", "Alerts", "Media & Nostr"]
    readonly property var activePlayer: Mpris.players.values.length > 0 ? Mpris.players.values[0] : null
    property string platformFilter: "all"
    property string channelSearch: ""

    function platformTag(plat) {
        const map = {
            whatsapp: "WA",
            signal: "SIG",
            telegram: "TG",
            discord: "DC",
            instagram: "IG",
            facebook: "FB",
            matrix: "MX"
        };
        return map[plat] || "MX";
    }

    function platformColor(plat) {
        if (plat === "whatsapp") return "#25D366";
        if (plat === "signal") return "#3A76F0";
        if (plat === "telegram") return "#26A5E4";
        if (plat === "discord") return "#5865F2";
        if (plat === "instagram") return "#E1306C";
        if (plat === "facebook") return "#1877F2";
        return hudState.colorSecondary;
    }

    function filteredRooms() {
        const rooms = (hudState.matrix && hudState.matrix.rooms) ? hudState.matrix.rooms : [];
        const q = channelSearch.trim().toLowerCase();
        return rooms.filter(function(r) {
            if (platformFilter !== "all" && r.platform !== platformFilter)
                return false;
            if (!q)
                return true;
            return (r.name || "").toLowerCase().indexOf(q) !== -1
                || (r.lastMessage || "").toLowerCase().indexOf(q) !== -1
                || (r.lastSender || "").toLowerCase().indexOf(q) !== -1;
        });
    }

    // Header
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        Text {
            text: "COMMS & CHANNELS"
            color: hudState.colorText
            font.pixelSize: 13
            font.weight: Font.Bold
            font.letterSpacing: 1.0
            Layout.fillWidth: true
        }
        Text {
            visible: Boolean(hudState.matrix && hudState.matrix.unreadCount > 0)
            text: (hudState.matrix ? hudState.matrix.unreadCount : 0) + " unread"
            color: hudState.colorSecondary
            font.pixelSize: 10
            font.family: "JetBrainsMono Nerd Font"
            font.bold: true
        }
        Button {
            text: "↻"
            onClicked: {
                hudState.playSfx("tab_click.wav");
                hudState.syncMatrixNow();
            }
            background: Rectangle { radius: 4; color: hudState.colorSurfaceLow }
            contentItem: Text { text: "↻"; color: hudState.colorMuted; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
        }
        Button {
            text: "✕"
            onClicked: hudState.toggleLeft()
            background: Rectangle { radius: 4; color: hudState.colorSurfaceLow }
            contentItem: Text { text: "✕"; color: hudState.colorMuted; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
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
                color: hudState.leftTab === index
                    ? Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.16)
                    : hudState.colorSurfaceLow
                border.width: 1
                border.color: hudState.leftTab === index ? hudState.colorSecondary : "transparent"

                Text {
                    anchors.centerIn: parent
                    text: {
                        if (index === 0 && hudState.matrix && hudState.matrix.unreadCount > 0)
                            return modelData + " " + hudState.matrix.unreadCount;
                        if (index === 1 && hudState.ntfyFeed && hudState.ntfyFeed.length > 0)
                            return modelData + " " + hudState.ntfyFeed.length;
                        return modelData;
                    }
                    color: hudState.leftTab === index ? hudState.colorText : hudState.colorMuted
                    font.pixelSize: 10
                    font.weight: hudState.leftTab === index ? Font.DemiBold : Font.Normal
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: hudState.setLeftTab(index)
                }
            }
        }
    }

    StackLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        currentIndex: hudState.leftTab

        // ═══════════════════════════════════════════════════════════════
        // TAB 0: Matrix Server & Mautrix Bridges Unified Channels
        // ═══════════════════════════════════════════════════════════════
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // Channel Directory & Bridge Overview View
            ScrollView {
                anchors.fill: parent
                clip: true
                visible: hudState.matrixRoomId === ""

                ColumnLayout {
                    width: root.width - 8
                    spacing: 8

                    // Matrix Homeserver + Bridge Health Card
                    Rectangle {
                        Layout.fillWidth: true
                        radius: 6
                        color: hudState.colorSurfaceLow
                        border.width: 1
                        border.color: Boolean(hudState.matrix && hudState.matrix.up)
                            ? Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.35)
                            : Qt.rgba(hudState.colorError.r, hudState.colorError.g, hudState.colorError.b, 0.45)
                        implicitHeight: mxHeadCol.implicitHeight + 14

                        ColumnLayout {
                            id: mxHeadCol
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 7
                            spacing: 6

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6
                                Rectangle {
                                    width: 8; height: 8; radius: 4
                                    color: Boolean(hudState.matrix && hudState.matrix.up) ? hudState.colorTertiary : hudState.colorError
                                }
                                Text {
                                    text: "MATRIX · " + ((hudState.matrix && hudState.matrix.domain) || "matrix.lovelain.lol")
                                    color: hudState.colorText
                                    font.pixelSize: 10
                                    font.bold: true
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }
                                Button {
                                    text: "Element ↗"
                                    implicitHeight: 20
                                    onClicked: hudState.openExternalUrl((hudState.matrix && hudState.matrix.elementUrl) || "https://element.lovelain.lol")
                                    background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.16) }
                                    contentItem: Text { text: parent.text; color: hudState.colorPrimary; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                            }

                            Text {
                                text: "BRIDGES ACTIVE (" + ((hudState.matrix && hudState.matrix.activeBridgeCount) || 0) + "/6) — click to filter or manage"
                                color: hudState.colorMuted
                                font.pixelSize: 8
                                font.bold: true
                            }

                            // Active Mautrix Bridge Grid
                            Flow {
                                Layout.fillWidth: true
                                spacing: 4
                                Repeater {
                                    model: (hudState.matrix && hudState.matrix.bridges) ? hudState.matrix.bridges : []
                                    Rectangle {
                                        required property var modelData
                                        readonly property bool isSel: root.platformFilter === modelData.id
                                        height: 22
                                        width: brRow.implicitWidth + 12
                                        radius: 4
                                        color: isSel
                                            ? Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.24)
                                            : Qt.rgba(0, 0, 0, 0.25)
                                        border.width: 1
                                        border.color: isSel ? root.platformColor(modelData.id) : Qt.rgba(1, 1, 1, 0.1)

                                        Row {
                                            id: brRow
                                            anchors.centerIn: parent
                                            spacing: 4
                                            Rectangle {
                                                anchors.verticalCenter: parent.verticalCenter
                                                width: 6; height: 6; radius: 3
                                                color: modelData.active ? root.platformColor(modelData.id) : hudState.colorError
                                            }
                                            Text {
                                                anchors.verticalCenter: parent.verticalCenter
                                                text: modelData.label + (modelData.roomCount > 0 ? (" (" + modelData.roomCount + ")") : "")
                                                color: hudState.colorText
                                                font.pixelSize: 9
                                                font.bold: isSel
                                            }
                                        }
                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: root.platformFilter = (root.platformFilter === modelData.id) ? "all" : modelData.id
                                        }
                                    }
                                }
                            }

                            // Bridge Bot DM Quick Bar when a bridge filter is selected & signed in
                            RowLayout {
                                visible: root.platformFilter !== "all" && root.platformFilter !== "matrix" && Boolean(hudState.matrix && hudState.matrix.loggedIn)
                                Layout.fillWidth: true
                                spacing: 6
                                Text {
                                    text: "Filter: " + root.platformFilter.toUpperCase()
                                    color: hudState.colorSecondary
                                    font.pixelSize: 9
                                    Layout.fillWidth: true
                                }
                                Button {
                                    text: "Open @" + root.platformFilter + "bot DM"
                                    implicitHeight: 20
                                    onClicked: hudState.openBridgeDm(root.platformFilter)
                                    background: Rectangle { radius: 4; color: Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.18); border.width: 1; border.color: hudState.colorSecondary }
                                    contentItem: Text { text: parent.text; color: hudState.colorSecondary; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                            }
                        }
                    }

                    // Matrix Login Form if not authenticated yet
                    Rectangle {
                        visible: !(hudState.matrix && hudState.matrix.loggedIn)
                        Layout.fillWidth: true
                        radius: 6
                        color: hudState.colorSurfaceLow
                        border.width: 1
                        border.color: Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.35)
                        implicitHeight: mxLoginCol.implicitHeight + 14

                        ColumnLayout {
                            id: mxLoginCol
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 7
                            spacing: 6

                            Text {
                                text: "CONNECT MATRIX ACCOUNT FOR LIVE ROOMS & BRIDGES"
                                color: hudState.colorSecondary
                                font.pixelSize: 9
                                font.bold: true
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }
                            TextField {
                                id: mxUserInput
                                Layout.fillWidth: true
                                height: 28
                                text: "t0psh31f"
                                placeholderText: "Matrix username (e.g. t0psh31f)"
                                color: hudState.colorText
                                placeholderTextColor: hudState.colorMuted
                                font.pixelSize: 10
                                background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.25); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.12) }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                TextField {
                                    id: mxSecretInput
                                    Layout.fillWidth: true
                                    height: 28
                                    echoMode: TextInput.Password
                                    placeholderText: "Password or syt_ access token..."
                                    color: hudState.colorText
                                    placeholderTextColor: hudState.colorMuted
                                    font.pixelSize: 10
                                    onAccepted: {
                                        hudState.loginMatrix(mxUserInput.text, text);
                                        text = "";
                                    }
                                    background: Rectangle { radius: 4; color: Qt.rgba(0, 0, 0, 0.25); border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.12) }
                                }
                                Button {
                                    text: hudState.matrixBusy ? "..." : "Connect"
                                    implicitHeight: 28
                                    onClicked: {
                                        hudState.loginMatrix(mxUserInput.text, mxSecretInput.text);
                                        mxSecretInput.text = "";
                                    }
                                    background: Rectangle { radius: 4; color: hudState.colorSecondary }
                                    contentItem: Text { text: parent.text; color: hudState.colorSurface; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                }
                            }
                            Text {
                                visible: hudState.matrixStatusMessage !== ""
                                text: hudState.matrixStatusMessage
                                color: hudState.colorError
                                font.pixelSize: 9
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }
                        }
                    }

                    // Channel Filter & Search (when connected)
                    ColumnLayout {
                        visible: Boolean(hudState.matrix && hudState.matrix.loggedIn)
                        Layout.fillWidth: true
                        spacing: 6

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            TextField {
                                Layout.fillWidth: true
                                height: 26
                                placeholderText: "Search Matrix & bridged chats..."
                                color: hudState.colorText
                                placeholderTextColor: hudState.colorMuted
                                font.pixelSize: 10
                                onTextChanged: root.channelSearch = text
                                background: Rectangle { radius: 4; color: hudState.colorSurfaceLow; border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.1) }
                            }
                            Rectangle {
                                height: 26
                                width: allPlatLbl.implicitWidth + 12
                                radius: 4
                                color: root.platformFilter === "all" ? hudState.colorSecondary : hudState.colorSurfaceLow
                                Text { id: allPlatLbl; anchors.centerIn: parent; text: "All"; color: root.platformFilter === "all" ? hudState.colorSurface : hudState.colorMuted; font.pixelSize: 9; font.bold: true }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.platformFilter = "all" }
                            }
                            Rectangle {
                                height: 26
                                width: mxOnlyLbl.implicitWidth + 12
                                radius: 4
                                color: root.platformFilter === "matrix" ? hudState.colorSecondary : hudState.colorSurfaceLow
                                Text { id: mxOnlyLbl; anchors.centerIn: parent; text: "MX"; color: root.platformFilter === "matrix" ? hudState.colorSurface : hudState.colorMuted; font.pixelSize: 9; font.bold: true }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.platformFilter = "matrix" }
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: "CHANNELS (" + root.filteredRooms().length + ")"
                                color: hudState.colorMuted
                                font.pixelSize: 9
                                font.bold: true
                                Layout.fillWidth: true
                            }
                            Text {
                                text: (hudState.matrix && hudState.matrix.userId) || ""
                                color: hudState.colorMuted
                                font.pixelSize: 8
                                font.family: "JetBrainsMono Nerd Font"
                            }
                            Text {
                                text: "Sign out"
                                color: hudState.colorMuted
                                font.pixelSize: 8
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hudState.logoutMatrix() }
                            }
                        }

                        Text {
                            visible: root.filteredRooms().length === 0
                            text: "No rooms match filter yet. Click a bridge pill above to open its bot DM and verify/pair."
                            color: hudState.colorMuted
                            font.pixelSize: 10
                            wrapMode: Text.WordWrap
                            Layout.fillWidth: true
                        }

                        Repeater {
                            model: root.filteredRooms()
                            Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                radius: 6
                                color: hudState.colorSurfaceLow
                                border.width: 1
                                border.color: (modelData.unreadCount || 0) > 0
                                    ? root.platformColor(modelData.platform)
                                    : Qt.rgba(1, 1, 1, 0.07)
                                implicitHeight: roomRowCol.implicitHeight + 12

                                ColumnLayout {
                                    id: roomRowCol
                                    anchors.top: parent.top
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.margins: 6
                                    spacing: 3

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 5
                                        Rectangle {
                                            height: 15
                                            width: pTagLbl.implicitWidth + 8
                                            radius: 3
                                            color: root.platformColor(modelData.platform)
                                            Text {
                                                id: pTagLbl
                                                anchors.centerIn: parent
                                                text: root.platformTag(modelData.platform)
                                                color: "#0b0e14"
                                                font.pixelSize: 8
                                                font.bold: true
                                            }
                                        }
                                        Text {
                                            text: modelData.name || modelData.roomId
                                            color: hudState.colorText
                                            font.pixelSize: 11
                                            font.bold: true
                                            elide: Text.ElideRight
                                            Layout.fillWidth: true
                                        }
                                        Rectangle {
                                            visible: (modelData.unreadCount || 0) > 0
                                            height: 16
                                            width: Math.max(16, unrdLbl.implicitWidth + 8)
                                            radius: 8
                                            color: hudState.colorSecondary
                                            Text { id: unrdLbl; anchors.centerIn: parent; text: String(modelData.unreadCount); color: hudState.colorSurface; font.pixelSize: 9; font.bold: true }
                                        }
                                    }
                                    Text {
                                        visible: Boolean(modelData.lastMessage)
                                        text: (modelData.lastSender ? (modelData.lastSender + ": ") : "") + (modelData.lastMessage || "")
                                        color: hudState.colorMuted
                                        font.pixelSize: 9
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                    }
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: hudState.openMatrixRoom(modelData)
                                }
                            }
                        }
                    }
                }
            } // end Directory ScrollView

            // Inline Matrix / Bridged Room Chat View
            ColumnLayout {
                anchors.fill: parent
                visible: hudState.matrixRoomId !== ""
                spacing: 6

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Button {
                        text: "← Channels"
                        implicitHeight: 24
                        onClicked: hudState.matrixRoomId = ""
                        background: Rectangle { radius: 4; color: hudState.colorSurfaceLow; border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.14) }
                        contentItem: Text { text: "← Channels"; color: hudState.colorSecondary; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    }
                    Rectangle {
                        height: 18
                        width: rmTagLbl.implicitWidth + 8
                        radius: 3
                        color: root.platformColor(hudState.matrixRoomPlatform)
                        Text { id: rmTagLbl; anchors.centerIn: parent; text: root.platformTag(hudState.matrixRoomPlatform); color: "#0b0e14"; font.pixelSize: 8; font.bold: true }
                    }
                    Text {
                        text: hudState.matrixRoomName
                        color: hudState.colorText
                        font.pixelSize: 11
                        font.bold: true
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                    Button {
                        text: "↻"
                        implicitHeight: 24
                        onClicked: hudState.loadMatrixMessages(hudState.matrixRoomId)
                        background: Rectangle { radius: 4; color: hudState.colorSurfaceLow }
                        contentItem: Text { text: "↻"; color: hudState.colorMuted; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    }
                }

                ScrollView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    ColumnLayout {
                        width: root.width - 10
                        spacing: 6

                        Text {
                            visible: !hudState.matrixRoomMessages || hudState.matrixRoomMessages.length === 0
                            text: hudState.matrixBusy ? "Loading room messages..." : "No recent plaintext messages in timeline."
                            color: hudState.colorMuted
                            font.pixelSize: 10
                        }

                        Repeater {
                            model: hudState.matrixRoomMessages || []
                            Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                radius: 6
                                color: modelData.mine
                                    ? Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.16)
                                    : hudState.colorSurfaceLow
                                border.width: 1
                                border.color: modelData.mine
                                    ? Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.4)
                                    : Qt.rgba(1, 1, 1, 0.08)
                                implicitHeight: mxMsgCol.implicitHeight + 10

                                ColumnLayout {
                                    id: mxMsgCol
                                    anchors.top: parent.top
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.margins: 5
                                    spacing: 2
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text { text: modelData.sender || ""; color: modelData.mine ? hudState.colorSecondary : hudState.colorTertiary; font.pixelSize: 8; font.bold: true; Layout.fillWidth: true }
                                        Text { text: modelData.time || ""; color: hudState.colorMuted; font.pixelSize: 8; font.family: "JetBrainsMono Nerd Font" }
                                    }
                                    Text { text: modelData.body || ""; color: hudState.colorText; font.pixelSize: 10; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                                }
                            }
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Button {
                        text: hudState.recording ? "⏹" : "🎙"
                        implicitWidth: 28
                        implicitHeight: 28
                        onClicked: hudState.toggleDictation("matrix")
                        background: Rectangle { radius: 4; color: hudState.recording ? hudState.colorError : hudState.colorSurfaceLow; border.width: 1; border.color: Qt.rgba(1, 1, 1, 0.14) }
                        contentItem: Text { text: parent.text; color: hudState.colorText; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    }
                    TextField {
                        id: mxComposeInput
                        Layout.fillWidth: true
                        height: 28
                        placeholderText: "Reply via Matrix bridge..."
                        color: hudState.colorText
                        placeholderTextColor: hudState.colorMuted
                        font.pixelSize: 10
                        Component.onCompleted: text = hudState.matrixDraft
                        onTextChanged: { if (hudState.matrixDraft !== text) hudState.matrixDraft = text; }
                        Connections {
                            target: hudState
                            function onMatrixDraftChanged() {
                                if (mxComposeInput.text !== hudState.matrixDraft)
                                    mxComposeInput.text = hudState.matrixDraft;
                            }
                        }
                        onAccepted: { hudState.sendMatrixMessage(text); hudState.matrixDraft = ""; }
                        background: Rectangle { radius: 4; color: hudState.colorSurfaceLow; border.width: 1; border.color: mxComposeInput.activeFocus ? hudState.colorSecondary : Qt.rgba(1, 1, 1, 0.12) }
                    }
                    Button {
                        text: hudState.matrixBusy ? "..." : "Send"
                        implicitHeight: 28
                        onClicked: { hudState.sendMatrixMessage(mxComposeInput.text); hudState.matrixDraft = ""; }
                        background: Rectangle { radius: 4; color: hudState.colorSecondary }
                        contentItem: Text { text: parent.text; color: hudState.colorSurface; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    }
                }
            } // end Room Chat ColumnLayout
        } // end Tab 0 Item

        // ═══════════════════════════════════════════════════════════════
        // TAB 1: GLaDOS Alerts & ntfy Triage Feed
        // ═══════════════════════════════════════════════════════════════
        ScrollView {
            clip: true
            ColumnLayout {
                width: root.width - 8
                spacing: 8

                Text {
                    text: "GLADOS VISUAL-AUDIO ALERTS (" + (hudState.gladosAlerts ? hudState.gladosAlerts.length : 0) + ")"
                    color: hudState.colorSecondary
                    font.pixelSize: 10
                    font.bold: true
                }

                Text {
                    visible: !(hudState.gladosAlerts && hudState.gladosAlerts.length > 0)
                    text: "No recent GLaDOS blocker/advisory alerts."
                    color: hudState.colorMuted
                    font.pixelSize: 10
                }

                Repeater {
                    model: hudState.gladosAlerts || []
                    Rectangle {
                        required property var modelData
                        Layout.fillWidth: true
                        radius: 6
                        color: hudState.colorSurfaceLow
                        border.width: 1
                        border.color: (modelData.risk === "high" || modelData.risk === "critical")
                            ? hudState.colorError
                            : Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.35)
                        implicitHeight: gaCol.implicitHeight + 12

                        ColumnLayout {
                            id: gaCol
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 6
                            spacing: 2
                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: modelData.title || "Alert"; color: hudState.colorText; font.pixelSize: 10; font.bold: true; Layout.fillWidth: true; elide: Text.ElideRight }
                                Text { text: "@" + (modelData.agent || "agent"); color: hudState.colorSecondary; font.pixelSize: 8 }
                            }
                            Text { text: modelData.issue || ""; color: hudState.colorMuted; font.pixelSize: 9; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                            Text { visible: Boolean(modelData.action); text: "Action: " + (modelData.action || ""); color: hudState.colorTertiary; font.pixelSize: 9; font.bold: true; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                        }
                    }
                }

                Text {
                    text: "NTFY & TRIAGE ALERTS (" + hudState.ntfyFeed.length + ")"
                    color: hudState.colorMuted
                    font.pixelSize: 10
                    font.weight: Font.Bold
                }

                Text {
                    visible: hudState.ntfyFeed.length === 0
                    text: "No recent ntfy alerts in the last 12h."
                    color: hudState.colorMuted
                    font.pixelSize: 11
                }

                Repeater {
                    model: hudState.ntfyFeed
                    Rectangle {
                        required property var modelData
                        Layout.fillWidth: true
                        implicitHeight: ntfyMsgCol.implicitHeight + 14
                        radius: 6
                        color: hudState.colorSurfaceLow
                        border.width: 1
                        border.color: modelData.priority >= 4 ? hudState.colorError : Qt.rgba(1, 1, 1, 0.08)

                        ColumnLayout {
                            id: ntfyMsgCol
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 7
                            spacing: 2
                            Text {
                                text: "[" + modelData.topic + "] " + modelData.title
                                color: modelData.priority >= 4 ? hudState.colorError : hudState.colorPrimary
                                font.pixelSize: 10
                                font.bold: true
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                            Text {
                                text: modelData.message
                                color: hudState.colorText
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                                Layout.fillWidth: true
                            }
                        }
                    }
                }
            }
        }

        // ═══════════════════════════════════════════════════════════════
        // TAB 2: MPRIS Now Playing & Nostr Stream
        // ═══════════════════════════════════════════════════════════════
        ScrollView {
            clip: true
            ColumnLayout {
                width: root.width - 8
                spacing: 10

                Rectangle {
                    Layout.fillWidth: true
                    height: 122
                    radius: 8
                    color: hudState.colorSurfaceLow
                    border.width: 1
                    border.color: Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.25)

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 12

                        Rectangle {
                            width: 84
                            height: 84
                            radius: 6
                            color: hudState.colorSurface
                            clip: true
                            Image {
                                anchors.fill: parent
                                source: root.activePlayer ? (root.activePlayer.trackArtUrl || "") : ""
                                fillMode: Image.PreserveAspectCrop
                                asynchronous: true
                            }
                            Text {
                                visible: !root.activePlayer || !root.activePlayer.trackArtUrl
                                anchors.centerIn: parent
                                text: "♫"
                                color: hudState.colorMuted
                                font.pixelSize: 24
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text {
                                text: root.activePlayer ? (root.activePlayer.trackTitle || "Nothing playing") : "No active MPRIS player"
                                color: hudState.colorText
                                font.pixelSize: 13
                                font.bold: true
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                            Text {
                                text: root.activePlayer ? (root.activePlayer.trackArtist || root.activePlayer.identity || "Spotify / Desktop") : "Launch Spotify or media player"
                                color: hudState.colorMuted
                                font.pixelSize: 11
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }

                            RowLayout {
                                spacing: 8
                                Button {
                                    text: "⏮"
                                    enabled: !!root.activePlayer
                                    onClicked: {
                                        hudState.playSfx("tab_click.wav");
                                        if (root.activePlayer) root.activePlayer.previous();
                                    }
                                }
                                Button {
                                    text: (root.activePlayer && root.activePlayer.isPlaying) ? "⏸" : "▶"
                                    enabled: !!root.activePlayer
                                    onClicked: {
                                        hudState.playSfx("tab_click.wav");
                                        if (root.activePlayer) root.activePlayer.togglePlaying();
                                    }
                                }
                                Button {
                                    text: "⏭"
                                    enabled: !!root.activePlayer
                                    onClicked: {
                                        hudState.playSfx("tab_click.wav");
                                        if (root.activePlayer) root.activePlayer.next();
                                    }
                                }
                            }
                        }
                    }
                }

                Text {
                    text: "NOSTR STREAM (" + hudState.nostrNotes.length + ")"
                    color: hudState.colorMuted
                    font.pixelSize: 10
                    font.weight: Font.Bold
                }

                Text {
                    visible: hudState.nostrNotes.length === 0
                    text: "Drop relay events into ~/.config/quickshell/hud/nostr_cache.json or connect a relay bridge."
                    color: hudState.colorMuted
                    font.pixelSize: 11
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }

                Repeater {
                    model: hudState.nostrNotes
                    Rectangle {
                        required property var modelData
                        Layout.fillWidth: true
                        implicitHeight: nostrCol.implicitHeight + 14
                        radius: 6
                        color: hudState.colorSurfaceLow
                        ColumnLayout {
                            id: nostrCol
                            anchors.top: parent.top
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.margins: 7
                            Text { text: modelData.author || "npub"; color: hudState.colorSecondary; font.pixelSize: 10; font.bold: true }
                            Text { text: modelData.content || ""; color: hudState.colorText; font.pixelSize: 11; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                        }
                    }
                }
            }
        }
    }
}
