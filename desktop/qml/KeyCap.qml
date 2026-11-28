import QtQuick

// Tecla dibujada: borde fino y texto pequeño.
Rectangle {
    id: root
    property alias text: label.text
    readonly property var th: Theme.t

    implicitWidth: Math.max(18, label.implicitWidth + 10)
    implicitHeight: 18
    radius: 4
    color: "transparent"
    border.width: 1
    border.color: th.line2

    Text {
        id: label
        anchors.centerIn: parent
        color: root.th.muted
        font.pixelSize: 11
    }
}
