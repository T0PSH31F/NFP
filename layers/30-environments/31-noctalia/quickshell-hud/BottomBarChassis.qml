import QtQuick
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: chassisWindow

    required property var hudState
    required property var shellScreen

    screen: shellScreen
    anchors {
        bottom: true
        left: true
        right: true
    }
    margins.bottom: 0
    implicitHeight: 44
    color: "transparent"
    exclusionMode: ExclusionMode.Ignore

    WlrLayershell.namespace: "quickshell-hud-bottombar"
    WlrLayershell.layer: WlrLayer.Top
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

    // Interactive only over the HUD bar status pills flanking the center orb
    mask: Region {
        Region { item: leftAgentsPill }
        Region { item: rightStatusRow }
    }

    Connections {
        target: hudState
        function onColorSurfaceChanged() { barCanvas.requestPaint(); }
        function onColorPrimaryChanged() { barCanvas.requestPaint(); }
        function onOrbColor1Changed() { barCanvas.requestPaint(); }
    }

    Canvas {
        id: barCanvas
        anchors.fill: parent
        antialiasing: true
        renderStrategy: Canvas.Cooperative

        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        Component.onCompleted: requestPaint()

        onPaint: {
            const ctx = getContext("2d");
            const w = width;
            const h = height;
            if (w <= 0 || h <= 0)
                return;

            ctx.clearRect(0, 0, w, h);

            const cx = w * 0.5;
            const marginEnds = 36.0;
            const yTop = 0.75;
            const yBot = h;
            const barLeft = marginEnds + 0.75;
            const barRight = w - marginEnds - 0.75;
            const ro = 21.5;

            // Orb sits at margins.bottom = 2 with 78x78 viewport -> center at y = h - 41 = 3
            const cy = h - 41.0;
            const R = 49.0;  // 39px orb radius + 10px breathing clearance
            const rf = 14.0; // G1-tangent top shoulder fillet

            const lfy = yTop + rf;
            const dyF = lfy - cy;
            const dxF = Math.sqrt((R + rf) * (R + rf) - dyF * dyF);
            const dyBot = yBot - cy;
            const dxBot = Math.sqrt(Math.max(0.0, R * R - dyBot * dyBot));

            const lfx = cx - dxF;
            const rfx = cx + dxF;

            const alphaL = Math.atan2(cy - lfy, dxF);
            const betaLStart = Math.atan2(lfy - cy, -dxF);
            const betaLEnd = Math.atan2(yBot - cy, -dxBot);

            const betaRStart = Math.atan2(yBot - cy, dxBot);
            const betaREnd = Math.atan2(lfy - cy, dxF);
            const alphaRStart = Math.atan2(cy - lfy, -dxF);

            const fillCol = Qt.rgba(hudState.colorSurface.r, hudState.colorSurface.g, hudState.colorSurface.b, 0.40);
            const glowCol = Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.24);
            const borderCol = Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.92);
            const cutoutGlowCol = Qt.rgba(hudState.orbColor1.r, hudState.orbColor1.g, hudState.orbColor1.b, 0.95);

            // Left wing
            ctx.beginPath();
            ctx.moveTo(barLeft + ro, yTop);
            ctx.lineTo(lfx, yTop);
            ctx.arc(lfx, lfy, rf, -Math.PI * 0.5, alphaL, false);
            ctx.arc(cx, cy, R, betaLStart, betaLEnd, true);
            ctx.lineTo(barLeft, yBot);
            ctx.lineTo(barLeft, yTop + ro);
            ctx.arc(barLeft + ro, yTop + ro, ro, Math.PI, -Math.PI * 0.5, false);
            ctx.closePath();

            ctx.fillStyle = fillCol;
            ctx.fill();
            ctx.lineWidth = 5.0;
            ctx.strokeStyle = glowCol;
            ctx.stroke();
            ctx.lineWidth = 1.5;
            ctx.strokeStyle = borderCol;
            ctx.stroke();

            // Right wing
            ctx.beginPath();
            ctx.moveTo(cx + dxBot, yBot);
            ctx.arc(cx, cy, R, betaRStart, betaREnd, true);
            ctx.arc(rfx, lfy, rf, alphaRStart, -Math.PI * 0.5, false);
            ctx.lineTo(barRight - ro, yTop);
            ctx.arc(barRight - ro, yTop + ro, ro, -Math.PI * 0.5, 0, false);
            ctx.lineTo(barRight, yBot);
            ctx.closePath();

            ctx.fillStyle = fillCol;
            ctx.fill();
            ctx.lineWidth = 5.0;
            ctx.strokeStyle = glowCol;
            ctx.stroke();
            ctx.lineWidth = 1.5;
            ctx.strokeStyle = borderCol;
            ctx.stroke();

            // Accent highlight along the two curved cutout arcs matching orb state
            ctx.lineWidth = 1.8;
            ctx.strokeStyle = cutoutGlowCol;

            ctx.beginPath();
            ctx.arc(lfx, lfy, rf, -Math.PI * 0.5, alphaL, false);
            ctx.arc(cx, cy, R, betaLStart, betaLEnd, true);
            ctx.stroke();

            ctx.beginPath();
            ctx.arc(cx, cy, R, betaRStart, betaREnd, true);
            ctx.arc(rfx, lfy, rf, alphaRStart, -Math.PI * 0.5, false);
            ctx.stroke();
        }
    }

    // Left of center Orb: Active Agents pill
    Rectangle {
        id: leftAgentsPill
        anchors.verticalCenter: parent.verticalCenter
        x: Math.max(46, Math.round(chassisWindow.width * 0.5 - 66 - width))
        height: 26
        width: agentsRow.implicitWidth + 16
        radius: 12
        color: Qt.rgba(hudState.colorSurfaceLow.r, hudState.colorSurfaceLow.g, hudState.colorSurfaceLow.b, 0.36)
        border.width: 1.5
        border.color: hudState.activeAgentCount > 0
            ? Qt.rgba(hudState.colorTertiary.r, hudState.colorTertiary.g, hudState.colorTertiary.b, 0.85)
            : Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.65)

        Row {
            id: agentsRow
            anchors.centerIn: parent
            spacing: 6
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: 7; height: 7; radius: 4
                color: hudState.activeAgentCount > 0 ? hudState.colorTertiary : hudState.colorMuted
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "AGENTS " + hudState.activeAgentCount
                color: hudState.colorText
                font.pixelSize: 10
                font.family: "JetBrainsMono Nerd Font"
                font.weight: Font.DemiBold
            }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: {
                hudState.rightOpen = true;
                hudState.setRightTab(4);
                hudState.playSfx("tab_click.wav");
            }
        }
    }

    // Right of center Orb: Active Tasks/To-Do count + Request Notification count
    Row {
        id: rightStatusRow
        anchors.verticalCenter: parent.verticalCenter
        x: Math.round(chassisWindow.width * 0.5 + 66)
        spacing: 6

        Rectangle {
            id: tasksBarPill
            height: 26
            width: tasksRow.implicitWidth + 16
            radius: 12
            color: Qt.rgba(hudState.colorSurfaceLow.r, hudState.colorSurfaceLow.g, hudState.colorSurfaceLow.b, 0.36)
            border.width: 1.5
            border.color: hudState.blockedTodoCount > 0
                ? hudState.colorError
                : (hudState.openTodoCount > 0
                    ? Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.88)
                    : Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.65))

            Row {
                id: tasksRow
                anchors.centerIn: parent
                spacing: 6
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 7; height: 7; radius: 4
                    color: hudState.blockedTodoCount > 0 ? hudState.colorError : (hudState.activeTodoCount > 0 ? "#ffb300" : hudState.colorPrimary)
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "TODOS " + hudState.openTodoCount + (hudState.blockedTodoCount > 0 ? (" · " + hudState.blockedTodoCount + "!") : "")
                    color: hudState.blockedTodoCount > 0 ? hudState.colorError : hudState.colorText
                    font.pixelSize: 10
                    font.family: "JetBrainsMono Nerd Font"
                    font.weight: Font.DemiBold
                }
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    hudState.rightOpen = true;
                    hudState.setRightTab(0);
                    hudState.playSfx("tab_click.wav");
                }
            }
        }

        Rectangle {
            id: reqBarPill
            height: 26
            width: reqRow.implicitWidth + 16
            radius: 12
            color: hudState.requestCount > 0
                ? Qt.rgba(hudState.colorSecondary.r, hudState.colorSecondary.g, hudState.colorSecondary.b, 0.24)
                : Qt.rgba(hudState.colorSurfaceLow.r, hudState.colorSurfaceLow.g, hudState.colorSurfaceLow.b, 0.36)
            border.width: 1.5
            border.color: hudState.requestCount > 0
                ? hudState.colorSecondary
                : Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.65)

            Row {
                id: reqRow
                anchors.centerIn: parent
                spacing: 6
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 7; height: 7; radius: 4
                    color: hudState.approvals && hudState.approvals.length > 0
                        ? "#ffb300"
                        : (hudState.requestCount > 0 ? hudState.colorSecondary : hudState.colorMuted)
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "REQ " + hudState.requestCount
                    color: hudState.requestCount > 0 ? hudState.colorText : hudState.colorMuted
                    font.pixelSize: 10
                    font.family: "JetBrainsMono Nerd Font"
                    font.weight: Font.DemiBold
                }
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    if (hudState.approvals && hudState.approvals.length > 0) {
                        hudState.rightOpen = true;
                        hudState.setRightTab(4);
                    } else {
                        hudState.leftOpen = true;
                        hudState.setLeftTab(0);
                    }
                    hudState.playSfx("tab_click.wav");
                }
            }
        }
    }
}
