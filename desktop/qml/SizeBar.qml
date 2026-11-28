import QtQuick

// Barra proporcional fina (pista + relleno).
Rectangle {
    id: bar
    property real frac: 0
    property color fill: Theme.t.accentText
    implicitHeight: 4
    radius: height / 2
    color: Theme.t.track
    Rectangle {
        width: parent.width * Math.max(0, Math.min(1, bar.frac))
        height: parent.height
        radius: parent.radius
        color: bar.fill
        Behavior on width { NumberAnimation { duration: 300; easing.type: Easing.OutCubic } }
    }
}
