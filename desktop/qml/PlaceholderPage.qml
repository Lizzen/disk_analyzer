import QtQuick
import QtQuick.Layouts

// Sección pendiente de portar a la interfaz nativa.
Item {
    id: page
    property string title
    property string icon
    property string description
    readonly property var th: Theme.t

    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(460, parent.width - 60)
        spacing: 10
        Icon { Layout.alignment: Qt.AlignHCenter; d: page.icon; size: 28; stroke: 1.2; color: page.th.dim }
        Text {
            Layout.alignment: Qt.AlignHCenter
            text: page.title
            color: page.th.text
            font.pixelSize: 20
            font.weight: Font.Light
            font.family: "Segoe UI Variable Display"
        }
        Text {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            lineHeight: 1.3
            text: page.description
            color: page.th.muted
        }
    }
}
