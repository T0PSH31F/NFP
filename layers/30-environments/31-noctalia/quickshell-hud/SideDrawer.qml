import QtQuick
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: drawerWindow

    required property var hudState
    required property string side // "left" or "right"
    required property bool open
    default property alias drawerContent: contentHost.data

    readonly property bool isLeft: side === "left"
    readonly property int targetWidth: Math.max(360, Math.round((screen ? screen.width : 1920) * 0.25))

    property real revealProgress: open ? 1.0 : 0.0

    Behavior on revealProgress {
        NumberAnimation {
            duration: 260
            easing.type: open ? Easing.OutCubic : Easing.InCubic
        }
    }

    anchors {
        top: true
        bottom: true
        left: isLeft
        right: !isLeft
    }
    margins {
        top: 50
        bottom: 50
        left: 0
        right: 0
    }

    implicitWidth: targetWidth
    color: "transparent"
    visible: revealProgress > 0.01
    exclusionMode: ExclusionMode.Ignore
    focusable: open

    WlrLayershell.namespace: "quickshell-hud-drawer"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: open ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None

    // Mechanical folding chassis anchored to the screen edge
    Item {
        anchors.fill: parent
        clip: true

        Rectangle {
            id: shellFrame
            y: 0
            height: parent.height
            width: Math.max(1, Math.round(parent.width * drawerWindow.revealProgress))
            x: drawerWindow.isLeft ? 0 : (parent.width - width)
            clip: true
            color: Qt.rgba(hudState.colorSurface.r, hudState.colorSurface.g, hudState.colorSurface.b, 0.94)
            border.width: 1
            border.color: Qt.rgba(hudState.colorPrimary.r, hudState.colorPrimary.g, hudState.colorPrimary.b, 0.42)
            radius: 10

            // Square off the outer screen-flush corners visually
            Rectangle {
                width: 10
                height: parent.height
                x: drawerWindow.isLeft ? 0 : (parent.width - 10)
                color: parent.color
            }

            // Inner 2px accent hinge line along the folding edge
            Rectangle {
                width: 2
                height: parent.height - 24
                y: 12
                x: drawerWindow.isLeft ? (parent.width - 2) : 0
                color: hudState.orbColor1
                opacity: 0.72
            }

            Item {
                id: contentHost
                y: 14
                width: drawerWindow.targetWidth - 28
                height: parent.height - 28
                x: drawerWindow.isLeft ? (parent.width - width - 14) : 14
                opacity: Math.max(0.0, (drawerWindow.revealProgress - 0.25) / 0.75)
            }
        }
    }
}
