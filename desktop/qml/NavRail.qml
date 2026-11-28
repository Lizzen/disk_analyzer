import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L

// Menú lateral con secciones, atajos y cifras de espacio recuperable.
Rectangle {
    id: rail
    property int page: 0
    property bool collapsed: false
    signal navigate(int index)
    signal toggleCollapsed()
    readonly property var th: Theme.t
    readonly property var info: Scan.info
    readonly property real recoverable: info.cacheBytes + Math.max(0, info.tempBytes) + info.dupBytes

    color: th.rail
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: rail.th.line }

    component NavItem: Rectangle {
        id: item
        property int index
        property string label
        property string icon
        property string badge: ""
        property string key: ""
        signal picked()
        readonly property bool on: rail.page === index

        Layout.fillWidth: true
        Layout.preferredHeight: 36
        radius: 7
        color: on ? rail.th.raised : mouse.containsMouse ? rail.th.surface : "transparent"

        Rectangle {
            visible: item.on
            width: 2; height: 18; radius: 1
            anchors.verticalCenter: parent.verticalCenter
            color: rail.th.accentText
        }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: rail.collapsed ? 0 : 10
            anchors.rightMargin: rail.collapsed ? 0 : 10
            spacing: 10
            Icon {
                Layout.alignment: rail.collapsed ? Qt.AlignHCenter : Qt.AlignLeft
                Layout.fillWidth: rail.collapsed
                d: item.icon
                color: item.on ? rail.th.text : rail.th.muted
                Rectangle {   // punto de aviso cuando no cabe la cifra
                    visible: rail.collapsed && item.badge !== ""
                    x: parent.width / 2 + 6; y: -2
                    width: 6; height: 6; radius: 3
                    color: rail.th.warn
                }
            }
            Text {
                visible: !rail.collapsed
                text: item.label
                color: item.on ? rail.th.text : rail.th.muted
                Layout.fillWidth: true
                elide: Text.ElideRight
            }
            Text {
                visible: !rail.collapsed && item.badge !== ""
                text: item.badge
                color: rail.th.warn
                font.pixelSize: 11
            }
            KeyCap { visible: !rail.collapsed && item.badge === "" && item.key !== ""; text: item.key }
        }
        MouseArea {
            id: mouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: item.index >= 0 ? rail.navigate(item.index) : item.picked()
            ToolTip.visible: rail.collapsed && containsMouse
            ToolTip.delay: 400
            ToolTip.text: item.label + (item.badge !== "" ? ", " + item.badge : "")
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 10
        anchors.topMargin: 14
        spacing: 2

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
        NavItem { index: 4; label: "Riesgos"; icon: L.ICON.warn; key: "5" }

        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; Layout.margins: 6; color: rail.th.line }

        NavItem { index: 5; label: "Ajustes"; icon: L.ICON.gear }

        Item { Layout.fillHeight: true }

        Text {
            Layout.fillWidth: true
            Layout.leftMargin: 10
            Layout.bottomMargin: 6
            visible: !rail.collapsed && rail.info.finishedAt > 0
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
            index: -1
            label: rail.collapsed ? "Expandir menú" : "Contraer menú"
            icon: rail.collapsed ? L.ICON.chevRight : L.ICON.chevLeft
            key: ""
            badge: ""
            onPicked: rail.toggleCollapsed()
        }
    }
}
