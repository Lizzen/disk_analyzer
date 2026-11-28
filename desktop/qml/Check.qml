import QtQuick
import "labels.js" as L

// Casilla de marcar.
Rectangle {
    id: box
    property bool checked: false
    signal toggled()
    readonly property var th: Theme.t
    implicitWidth: 16
    implicitHeight: 16
    radius: 4
    color: checked ? th.accent : "transparent"
    border.width: checked ? 0 : 1.5
    border.color: mouse.containsMouse ? th.muted : th.line2
    Icon {
        anchors.centerIn: parent
        visible: box.checked
        d: L.ICON.check
        size: 12
        stroke: 2
        color: box.th.onAccent
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        anchors.margins: -6
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: box.toggled()
    }
}
