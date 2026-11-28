import QtQuick
import QtQuick.Layouts

// Cabecera de sección: título, subtítulo y acciones a la derecha.
RowLayout {
    id: head
    property string title
    property string subtitle: ""
    default property alias actions: actionsRow.data
    readonly property var th: Theme.t
    spacing: 16

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 4
        Text {
            text: head.title
            color: head.th.text
            font.family: "Segoe UI Variable Display"
            font.pixelSize: 26
            font.weight: Font.Light
        }
        Text {
            visible: head.subtitle !== ""
            Layout.fillWidth: true
            text: head.subtitle
            color: head.th.muted
            wrapMode: Text.WordWrap
            textFormat: Text.StyledText
        }
    }
    Row {
        id: actionsRow
        Layout.alignment: Qt.AlignBottom
        spacing: 8
    }
}
