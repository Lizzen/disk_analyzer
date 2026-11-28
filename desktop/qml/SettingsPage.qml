import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L

// Ajustes: selector de tema con vista previa en miniatura.
Item {
    id: page
    readonly property var th: Theme.t

    component ThemeCard: Rectangle {
        id: card
        required property var modelData
        readonly property bool on: Theme.currentId === modelData.id
        width: 208
        height: 158
        radius: 10
        color: "transparent"
        border.width: on ? 2 : 1
        border.color: on ? page.th.accentText : mouse.containsMouse ? page.th.line2 : page.th.line

        // miniatura del diseño con los colores del tema
        Rectangle {
            id: mini
            x: 8; y: 8
            width: parent.width - 16
            height: 104
            radius: 6
            color: card.modelData.bg
            clip: true
            Rectangle { width: parent.width; height: 12; color: card.modelData.rail }
            Rectangle { y: 12; width: 34; height: parent.height - 12; color: card.modelData.rail }
            Rectangle { x: parent.width - 46; y: 12; width: 46; height: parent.height - 12; color: card.modelData.side }
            Rectangle { x: 6; y: 20; width: 22; height: 5; radius: 2; color: card.modelData.line }
            Rectangle { x: 6; y: 29; width: 18; height: 3; radius: 1; color: card.modelData.line }
            Rectangle { x: 6; y: 35; width: 20; height: 3; radius: 1; color: card.modelData.line }
            Rectangle { x: 42; y: 19; width: 30; height: 9; radius: 2; color: card.modelData.text; opacity: 0.85 }
            Grid {
                x: 42; y: 34
                rows: 4
                flow: Grid.TopToBottom
                spacing: 2
                Repeater {
                    model: 40
                    Rectangle {
                        required property int index
                        width: 5; height: 5; radius: 2.5
                        readonly property int band: Math.floor(index / 4)
                        color: band < card.modelData.swatch.length ? card.modelData.swatch[band] : "transparent"
                        border.width: band < card.modelData.swatch.length ? 0 : 1
                        border.color: card.modelData.line
                    }
                }
            }
            Repeater {
                model: 3
                Rectangle {
                    required property int index
                    x: 42; y: 66 + index * 11
                    width: parent.width - 96; height: 7; radius: 2
                    color: index === 0 ? Qt.alpha(card.modelData.accent, 0.18) : "transparent"
                    Rectangle { x: 3; y: 2; width: 4; height: 3; radius: 1.5; color: card.modelData.swatch[index] }
                    Rectangle { x: 10; y: 2; width: parent.width * 0.4; height: 3; radius: 1; color: card.modelData.muted }
                }
            }
            Rectangle { x: parent.width - 40; y: 20; width: 34; height: 5; radius: 2; color: card.modelData.muted }
            Rectangle { x: parent.width - 40; y: 32; width: 34; height: 7; radius: 2; color: card.modelData.accent }
        }

        RowLayout {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 12
            anchors.bottomMargin: 11
            Text { text: card.modelData.label; color: page.th.text; Layout.fillWidth: true; elide: Text.ElideRight }
            Text {
                visible: card.modelData.id === "grafito"
                text: "predeterminado"
                color: page.th.dim
                font.pixelSize: 11
            }
            Icon { visible: card.on; d: L.ICON.check; size: 14; stroke: 2; color: page.th.accentText }
        }

        MouseArea {
            id: mouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: Theme.setTheme(card.modelData.id)
        }
    }

    Flickable {
        anchors.fill: parent
        contentHeight: col.implicitHeight + 60
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { contentItem: Rectangle { implicitWidth: 6; radius: 3; color: page.th.line2 } }

        ColumnLayout {
            id: col
            x: 30; y: 26
            width: parent.width - 60
            spacing: 0

            Text { text: "Ajustes"; color: page.th.text; font.pixelSize: 26; font.weight: Font.Light; font.family: "Segoe UI Variable Display" }

            Text { Layout.topMargin: 26; text: "Tema"; color: page.th.text; font.pixelSize: 15; font.weight: Font.DemiBold }
            Text {
                Layout.topMargin: 4
                text: "El cambio se aplica al momento y se recuerda para la próxima vez."
                color: page.th.muted
            }

            Text { Layout.topMargin: 18; text: "Oscuros"; color: page.th.muted; font.pixelSize: 12 }
            Flow {
                Layout.fillWidth: true
                Layout.topMargin: 8
                spacing: 14
                Repeater { model: Theme.themes.filter(t => !t.light); delegate: ThemeCard {} }
            }

            Text { Layout.topMargin: 22; text: "Claros"; color: page.th.muted; font.pixelSize: 12 }
            Flow {
                Layout.fillWidth: true
                Layout.topMargin: 8
                spacing: 14
                Repeater { model: Theme.themes.filter(t => t.light); delegate: ThemeCard {} }
            }

            Text { Layout.topMargin: 34; text: "Atajos de teclado"; color: page.th.text; font.pixelSize: 15; font.weight: Font.DemiBold }
            ShortcutList { Layout.topMargin: 12 }
        }
    }
}
