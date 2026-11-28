import QtQuick
import QtQuick.Layouts
import "labels.js" as L

// Sección plegable de Ajustes: cabecera con icono, título, resumen y flecha.
// Recuerda si estaba abierta (Prefs "settings/<key>").
Rectangle {
    id: sec
    property string key
    property string title
    property string summary: ""
    property string icon: ""
    property bool open: Prefs.get("settings/" + key) === true || Prefs.get("settings/" + key) === "true"
    default property alias content: body.data
    readonly property var th: Theme.t

    function toggle() { open = !open; Prefs.set("settings/" + key, open); }
    function expand() { if (!open) toggle(); }

    Layout.fillWidth: true
    Layout.maximumWidth: 980
    implicitHeight: header.height + (open ? body.implicitHeight + 22 : 0)
    clip: true
    radius: 12
    color: open ? th.surface : head.containsMouse ? th.surface : "transparent"
    border.color: open ? th.line2 : th.line
    Behavior on implicitHeight { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }

    Item {
        id: header
        width: parent.width
        height: 58
        MouseArea { id: head; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: sec.toggle() }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 18
            anchors.rightMargin: 16
            spacing: 14
            Rectangle {
                width: 32; height: 32; radius: 9
                color: Qt.alpha(sec.th.accentText, 0.12)
                Icon { anchors.centerIn: parent; d: sec.icon; size: 16; color: sec.th.accentText }
            }
            Text { text: sec.title; color: sec.th.text; font.pixelSize: 15; font.weight: Font.DemiBold }
            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignRight
                text: sec.summary
                color: sec.th.muted
                elide: Text.ElideRight
            }
            Icon {
                d: L.ICON.chevDown
                size: 14
                color: sec.th.muted
                rotation: sec.open ? 180 : 0
                Behavior on rotation { NumberAnimation { duration: 180 } }
            }
        }
    }

    ColumnLayout {
        id: body
        x: 18
        y: header.height
        width: parent.width - 36
        spacing: 12
        opacity: sec.open ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 150 } }
    }
}
