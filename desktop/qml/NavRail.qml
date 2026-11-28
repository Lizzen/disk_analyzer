import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L

// Menú lateral. Misma geometría plegado y expandido: los iconos no se mueven,
// el ancho se desliza y los textos se desvanecen. Plegado muestra globos de
// ayuda (nombre + atajo) y un punto de aviso sobre el icono.
Rectangle {
    id: rail
    property int page: 0
    property bool collapsed: false
    signal navigate(int index)
    signal toggleCollapsed()
    readonly property var th: Theme.t
    readonly property var info: Scan.info
    readonly property real recoverable: info.regenBytes + Math.max(0, info.tempBytes) + info.dupBytes
    // 1 = expandido, 0 = plegado (animado: los textos siguen al ancho)
    property real reveal: collapsed ? 0 : 1
    Behavior on reveal { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }

    readonly property int pad: 8          // margen lateral fijo
    readonly property int iconX: 14       // icono centrado en el raíl plegado (60 px)

    color: th.rail
    clip: true
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: rail.th.line }

    component NavItem: Item {
        id: item
        property int index: -1
        property string label
        property string icon
        property string badge: ""
        property color badgeColor: rail.th.warn
        property string key: ""
        signal picked()
        readonly property bool on: rail.page === index
        readonly property bool hot: mouse.containsMouse

        Layout.fillWidth: true
        Layout.preferredHeight: 40

        Rectangle {
            anchors.fill: parent
            radius: 8
            color: item.on ? Qt.alpha(rail.th.accentText, 0.14) : item.hot ? rail.th.surface : "transparent"
        }
        Rectangle {   // marca de sección activa
            visible: item.on
            x: -rail.pad + 1
            width: 3; height: 18; radius: 1.5
            anchors.verticalCenter: parent.verticalCenter
            color: rail.th.accentText
        }

        Icon {
            id: ico
            x: rail.iconX
            anchors.verticalCenter: parent.verticalCenter
            d: item.icon
            size: 17
            color: item.on ? rail.th.accentText : item.hot ? rail.th.text : rail.th.muted
        }
        // punto de aviso (visible al plegar)
        Rectangle {
            visible: item.badge !== "" && opacity > 0
            opacity: 1 - rail.reveal
            x: ico.x + ico.width - 2; y: ico.y - 3
            width: 8; height: 8; radius: 4
            color: item.badgeColor
            border.width: 2
            border.color: rail.th.rail
        }

        RowLayout {
            x: rail.iconX + 30
            width: item.width - x - 8
            height: parent.height
            spacing: 8
            opacity: rail.reveal
            visible: opacity > 0.01
            Text {
                text: item.label
                color: item.on || item.hot ? rail.th.text : rail.th.muted
                font.weight: item.on ? Font.Medium : Font.Normal
                Layout.fillWidth: true
                elide: Text.ElideRight
            }
            Text { visible: item.badge !== ""; text: item.badge; color: item.badgeColor; font.pixelSize: 11 }
            KeyCap { visible: item.badge === "" && item.key !== ""; text: item.key }
        }

        MouseArea {
            id: mouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: item.index >= 0 ? rail.navigate(item.index) : item.picked()
        }

        ToolTip {
            visible: rail.collapsed && item.hot
            delay: 300
            x: item.width + 10
            y: (item.height - height) / 2
            padding: 0
            background: Rectangle { radius: 7; color: rail.th.raised; border.color: rail.th.line2 }
            contentItem: Row {
                padding: 8
                leftPadding: 10
                spacing: 8
                Text { text: item.label; color: rail.th.text; anchors.verticalCenter: parent.verticalCenter }
                Text {
                    visible: item.badge !== ""
                    text: item.badge
                    color: item.badgeColor
                    font.pixelSize: 12
                    anchors.verticalCenter: parent.verticalCenter
                }
                KeyCap { visible: item.key !== ""; text: item.key; anchors.verticalCenter: parent.verticalCenter }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: rail.pad
        anchors.rightMargin: rail.pad
        anchors.topMargin: 12
        anchors.bottomMargin: 10
        spacing: 3

        NavItem { index: 0; label: "Archivos"; icon: L.ICON.file; key: "1" }
        NavItem { index: 1; label: "Carpetas"; icon: L.ICON.folder; key: "2" }
        NavItem {
            index: 2; label: "Duplicados"; icon: L.ICON.dup; key: "3"
            badge: rail.info.dupBytes > 0 ? Fmt.size(rail.info.dupBytes) : ""
        }
        NavItem {
            index: 3; label: "Limpieza"; icon: L.ICON.trash; key: "4"
            badge: rail.info.hasResult && rail.recoverable > 0 ? Fmt.size(rail.recoverable) : ""
        }
        NavItem {
            index: 4; label: "Riesgos"; icon: L.ICON.warn; key: "5"
            badge: rail.info.riskCount > 0 ? String(rail.info.riskCount) : ""
            badgeColor: rail.info.riskHigh > 0 ? rail.th.danger : rail.th.warn
        }
        NavItem { index: 5; label: "Sistema"; icon: L.ICON.chip; key: "6" }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            Layout.topMargin: 8
            Layout.bottomMargin: 8
            Layout.leftMargin: 6
            Layout.rightMargin: 6
            color: rail.th.line
        }

        NavItem { index: 6; label: "Ajustes"; icon: L.ICON.gear; key: "Ctrl ," }

        Item { Layout.fillHeight: true }

        Text {
            Layout.preferredWidth: 196 - 2 * rail.pad - 20
            Layout.leftMargin: 10
            Layout.bottomMargin: 8
            visible: rail.info.finishedAt > 0 && opacity > 0.01
            opacity: rail.reveal
            color: rail.th.dim
            font.pixelSize: 12
            lineHeight: 1.3
            wrapMode: Text.WordWrap
            text: {
                var d = new Date(rail.info.finishedAt * 1000);
                var today = new Date();
                var day = d.toDateString() === today.toDateString() ? "hoy" : Qt.formatDate(d, "d/M");
                return "Último análisis\n" + day + " a las " + Qt.formatTime(d, "hh:mm")
                     + ", duró " + Fmt.duration(rail.info.elapsed);
            }
        }

        NavItem {
            label: rail.collapsed ? "Expandir menú" : "Contraer menú"
            icon: rail.collapsed ? L.ICON.chevRight : L.ICON.chevLeft
            key: rail.collapsed ? "Ctrl B" : ""
            onPicked: rail.toggleCollapsed()
        }
    }
}
