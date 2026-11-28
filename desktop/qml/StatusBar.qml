import QtQuick
import QtQuick.Layouts
import "labels.js" as L

// Barra inferior: atajos de teclado y estado del análisis.
Rectangle {
    id: status
    property real unit: 0
    readonly property var th: Theme.t
    color: th.rail
    implicitHeight: 30
    Rectangle { width: parent.width; height: 1; color: status.th.line }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        spacing: 20

        Repeater {
            model: [["↑↓", "moverse"], ["Espacio", "marcar"], ["Intro", "abrir carpeta"],
                    ["Supr", "papelera"], ["/", "filtrar"], ["F1", "todos los atajos"]]
            delegate: Row {
                required property var modelData
                spacing: 6
                KeyCap { text: parent.modelData[0]; anchors.verticalCenter: parent.verticalCenter }
                Text { text: parent.modelData[1]; color: status.th.dim; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
            }
        }
        Item { Layout.fillWidth: true }
        Text {
            Layout.maximumWidth: status.width * 0.4
            elide: Text.ElideMiddle
            color: Scan.info.busy !== "" ? status.th.accentText : status.th.muted
            font.pixelSize: 12
            text: Scan.info.busy !== "" ? Scan.info.busy
                : Scan.info.scanning ? Scan.info.current
                : status.unit > 0 ? "Cada punto es " + L.unitText(status.unit) : ""
        }
    }
}
