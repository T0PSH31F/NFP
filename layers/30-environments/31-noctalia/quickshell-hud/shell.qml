import QtQuick
import Quickshell
import Quickshell.Io

ShellRoot {
    id: root

    ThemeState {
        id: stateObj
    }

    Variants {
        model: Quickshell.screens
        BottomBarChassis {
            required property var modelData
            shellScreen: modelData
            hudState: stateObj
        }
    }

    Variants {
        model: Quickshell.screens
        GyroOrb {
            required property var modelData
            shellScreen: modelData
            hudState: stateObj
        }
    }

    SideDrawer {
        hudState: stateObj
        side: "left"
        open: stateObj.leftOpen
        LeftCommsMediaTabs {
            anchors.fill: parent
            hudState: stateObj
        }
    }

    SideDrawer {
        hudState: stateObj
        side: "right"
        open: stateObj.rightOpen
        RightAgentTabs {
            anchors.fill: parent
            hudState: stateObj
        }
    }

    IpcHandler {
        target: "hud"

        function toggleLeft(): void { stateObj.toggleLeft(); }
        function toggleRight(): void { stateObj.toggleRight(); }
        function toggleBoth(): void { stateObj.toggleBoth(); }
        function cycleMode(): void { stateObj.cycleMode(); }
        function refresh(): void { stateObj.refresh(); }
        function openRightTab(tabIndex: int): void {
            stateObj.rightOpen = true;
            stateObj.setRightTab(tabIndex);
        }
        function openLeftTab(tabIndex: int): void {
            stateObj.leftOpen = true;
            stateObj.setLeftTab(tabIndex);
        }
    }
}
