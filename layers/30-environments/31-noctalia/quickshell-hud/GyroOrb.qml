import QtQuick
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: orbWindow

    required property var hudState
    required property var shellScreen

    screen: shellScreen
    anchors.bottom: true
    margins.bottom: 2
    implicitWidth: 236
    implicitHeight: 110
    color: "transparent"
    exclusionMode: ExclusionMode.Ignore

    WlrLayershell.namespace: "quickshell-hud-orb"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

    mask: Region {
        item: orbViewport
    }

    property bool hovered: false
    property real hoverAnim: hovered ? 1.0 : 0.0

    Behavior on hoverAnim {
        NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
    }

    Item {
        anchors.fill: parent

        Item {
            id: orbViewport
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            width: 78
            height: 78
            scale: orbWindow.hovered ? 1.09 : 1.0

            Behavior on scale {
                NumberAnimation { duration: 180; easing.type: Easing.OutCubic }
            }

            ShaderEffect {
                anchors.fill: parent
                fragmentShader: hudState.shaderUrl
                blending: true

                property real uTime: hudState.elapsedTime
                property real uSpeed: hudState.currentSpeed
                property real uIntensity: hudState.currentIntensity
                property real uAngle1: hudState.angle1
                property real uAngle2: hudState.angle2
                property real uAngle3: hudState.angle3
                property real uHover: orbWindow.hoverAnim
                property color uColorPrimary: hudState.orbColor1
                property color uColorSecondary: hudState.orbColor2
            }

            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
                cursorShape: Qt.PointingHandCursor
                onEntered: orbWindow.hovered = true
                onExited: orbWindow.hovered = false
                onClicked: mouse => {
                    if (mouse.button === Qt.LeftButton) {
                        hudState.toggleRight();
                    } else if (mouse.button === Qt.RightButton) {
                        hudState.toggleLeft();
                    } else if (mouse.button === Qt.MiddleButton) {
                        hudState.cycleMode();
                    }
                }
                onWheel: wheel => {
                    if (wheel.angleDelta.y > 0)
                        hudState.playSfx("tab_click.wav");
                    hudState.refresh();
                }
            }
        }

        // Compact status badge revealed cleanly above the orb on hover or non-nominal telemetry
        Rectangle {
            id: statusPill
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: orbViewport.top
            anchors.bottomMargin: 4
            radius: 6
            height: 22
            width: pillLabel.implicitWidth + 18
            color: Qt.rgba(hudState.colorSurfaceLow.r, hudState.colorSurfaceLow.g, hudState.colorSurfaceLow.b, 0.92)
            border.width: 1
            border.color: hudState.orbColor1
            opacity: (orbWindow.hovered || hudState.orbMode !== "nominal" || hudState.manualModeOverride !== "") ? 1.0 : 0.0
            visible: opacity > 0.02

            Behavior on opacity {
                NumberAnimation { duration: 180 }
            }

            Text {
                id: pillLabel
                anchors.centerIn: parent
                text: hudState.orbLabel
                color: hudState.colorText
                font.pixelSize: 10
                font.family: "JetBrainsMono Nerd Font"
                font.weight: Font.Medium
            }
        }
    }
}
