import QtQuick
import QtQuick.Controls.Basic

// Botón de la interfaz: variantes "ghost" (borde), "primary" (acento) y "danger".
Rectangle {
    id: root
    property string text: ""
    property string icon: ""
    property string kind: "ghost"
    property bool enabled2: true
    property bool compact: false
    property string tip: ""             // texto de ayuda al pasar el ratón
    signal clicked()
    readonly property var th: Theme.t

    readonly property color fg: kind === "primary" ? th.onAccent
                              : kind === "danger" ? th.onDanger
                              : kind === "flat" ? th.muted : th.text

    implicitWidth: row.implicitWidth + (compact ? 20 : 24)
    implicitHeight: compact ? 28 : 32
    radius: 7
    opacity: enabled2 ? 1 : 0.45
    color: kind === "primary" ? th.accent
         : kind === "danger" ? th.danger
         : mouse.containsMouse && enabled2 ? th.raised : "transparent"
    border.width: kind === "ghost" ? 1 : 0
    border.color: th.line2

    Rectangle {
        anchors.fill: parent
        radius: parent.radius
        color: root.fg
        opacity: (root.kind === "primary" || root.kind === "danger") && mouse.containsMouse && root.enabled2 ? 0.1 : 0
    }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 7
        Icon {
            visible: root.icon !== ""
            d: root.icon
            color: root.fg
            size: 14
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            visible: root.text !== ""
            text: root.text
            color: root.fg
            font.pixelSize: 13
            font.weight: root.kind === "primary" || root.kind === "danger" ? Font.DemiBold : Font.Normal
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: root.enabled2 ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: if (root.enabled2) root.clicked()
        ToolTip.visible: root.tip !== "" && containsMouse
        ToolTip.delay: 400
        ToolTip.text: root.tip
    }
}
