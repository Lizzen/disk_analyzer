import QtQuick
import QtQuick.Layouts
import "labels.js" as L

// Fila de la lista de archivos: marca, nombre con etiqueta, ruta, barra, fecha y tamaño.
Rectangle {
    id: row
    required property int index
    required property string path
    required property string name
    required property string category
    required property string dir
    required property string sizeText
    required property string when
    required property real frac
    required property bool marked
    property bool current: ListView.isCurrentItem
    signal activated()
    signal opened()
    signal menuRequested(real mx, real my)

    readonly property var th: Theme.t
    readonly property color catColor: th.cats[category] || th.muted
    readonly property var tag: th.tags[category] || { bg: th.raised, fg: th.muted }

    width: ListView.view ? ListView.view.width : 0
    height: 60
    radius: 7
    color: current && row.ListView.view.activeFocus ? th.cur
         : marked ? th.sel
         : mouse.containsMouse ? th.surface : "transparent"
    border.width: current && row.ListView.view.activeFocus ? 1 : 0
    border.color: th.curRing

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: (m) => {
            row.activated();
            if (m.button === Qt.RightButton) row.menuRequested(m.x, m.y);
        }
        onDoubleClicked: (m) => { if (m.button === Qt.LeftButton) row.opened(); }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 10
        anchors.rightMargin: 10
        spacing: 12

        Rectangle {
            Layout.preferredWidth: 16
            Layout.preferredHeight: 16
            radius: 4
            color: row.marked ? row.th.accent : "transparent"
            border.width: row.marked ? 0 : 1.5
            border.color: checkMouse.containsMouse ? row.th.muted : row.th.line2
            Icon {
                anchors.centerIn: parent
                visible: row.marked
                d: L.ICON.check
                size: 12
                stroke: 2
                color: row.th.onAccent
            }
            MouseArea {
                id: checkMouse
                anchors.fill: parent
                anchors.margins: -6
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: { row.activated(); Files.toggleMark(row.index); }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2

            RowLayout {
                spacing: 8
                Rectangle { width: 8; height: 8; radius: 4; color: row.catColor }
                Text {
                    text: row.name
                    color: row.th.text
                    elide: Text.ElideMiddle
                    Layout.maximumWidth: row.width * 0.45
                }
                Rectangle {
                    implicitWidth: tagText.implicitWidth + 12
                    implicitHeight: 17
                    radius: 4
                    color: row.tag.bg
                    Text {
                        id: tagText
                        anchors.centerIn: parent
                        text: L.tagName(row.category)
                        color: row.tag.fg
                        font.pixelSize: 11
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                Layout.leftMargin: 16
                text: row.dir
                color: row.th.dim
                font.pixelSize: 12
                elide: Text.ElideMiddle
            }
            Rectangle {
                Layout.leftMargin: 16
                Layout.topMargin: 4
                Layout.fillWidth: true
                Layout.maximumWidth: 600
                height: 3
                radius: 2
                color: row.th.track
                Rectangle {
                    width: parent.width * Math.max(0.004, Math.min(1, row.frac))
                    height: parent.height
                    radius: 2
                    color: row.catColor
                    opacity: 0.85
                }
            }
        }

        Text {
            Layout.preferredWidth: 110
            horizontalAlignment: Text.AlignRight
            text: row.when
            color: row.th.muted
            font.pixelSize: 12
        }
        Text {
            Layout.preferredWidth: 90
            horizontalAlignment: Text.AlignRight
            text: row.sizeText
            color: row.th.text
            font.pixelSize: 14
            font.weight: Font.DemiBold
            font.features: { "tnum": 1 }
        }
    }
}
