import QtQuick
import QtQuick.Layouts
import "labels.js" as L

// Barra de título propia: logo, unidades, botón de análisis y controles de ventana.
Rectangle {
    id: bar
    required property var window
    property string drive: ""
    property string driveLabel: ""   // "C:" en Windows; "/", "/home"... en Linux
    signal driveClicked(string root)
    signal scanClicked()
    readonly property var th: Theme.t
    readonly property bool scanning: Scan.info.scanning

    color: th.rail
    implicitHeight: 40

    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: bar.th.line }

    // Zona de arrastre (todo lo que no es un control)
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton
        onPressed: bar.window.startSystemMove()
        onDoubleClicked: bar.window.toggleMaximized()
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 14
        spacing: 0

        Image {
            Layout.preferredWidth: 20
            Layout.preferredHeight: 20
            Layout.rightMargin: 10
            source: "../../assets/icon/logo-small.png"
            smooth: true
            mipmap: true
        }

        Text {
            text: "Disk Analyzer"
            color: bar.th.text
            font.pixelSize: 13
            font.weight: Font.DemiBold
            Layout.rightMargin: 22
        }

        Repeater {
            model: Scan.drives
            delegate: Rectangle {
                id: chip
                required property var modelData
                readonly property bool on: modelData.root === bar.drive
                Layout.preferredHeight: 28
                Layout.preferredWidth: chipRow.implicitWidth + 20
                Layout.rightMargin: 4
                radius: 6
                color: on ? bar.th.raised : chipMouse.containsMouse ? bar.th.surface : "transparent"

                Row {
                    id: chipRow
                    anchors.centerIn: parent
                    spacing: 8
                    Text {
                        text: chip.modelData.label
                        color: chip.on ? bar.th.text : bar.th.muted
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Rectangle {
                        width: 42; height: 4; radius: 2
                        color: bar.th.line2
                        anchors.verticalCenter: parent.verticalCenter
                        Rectangle {
                            width: parent.width * (chip.modelData.total > 0 ? chip.modelData.used / chip.modelData.total : 0)
                            height: parent.height; radius: 2
                            color: chip.on ? bar.th.text : bar.th.muted
                        }
                    }
                    Text {
                        text: Fmt.size(chip.modelData.free) + " libres"
                        color: chip.on ? bar.th.text : bar.th.muted
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                MouseArea {
                    id: chipMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: bar.driveClicked(chip.modelData.root)
                }
            }
        }

        Button2 {
            Layout.leftMargin: 10
            compact: true
            icon: bar.scanning ? L.ICON.stop : L.ICON.refresh
            text: bar.scanning ? "Detener" : (Scan.info.hasResult && Scan.info.root === bar.drive ? "Volver a analizar" : "Analizar " + bar.driveLabel)
            onClicked: bar.scanClicked()
        }

        Item { Layout.fillWidth: true }

        Repeater {
            model: [
                { icon: L.ICON.minimize, act: "min" },
                { icon: bar.window.visibility === 4 ? L.ICON.restore : L.ICON.maximize, act: "max" },
                { icon: L.ICON.close, act: "close" }
            ]
            delegate: Rectangle {
                id: cap
                required property var modelData
                Layout.preferredWidth: 46
                Layout.fillHeight: true
                color: capMouse.containsMouse ? (modelData.act === "close" ? "#e81123" : bar.th.raised) : "transparent"
                Icon {
                    anchors.centerIn: parent
                    d: cap.modelData.icon
                    size: 14
                    stroke: 1.1
                    color: capMouse.containsMouse && cap.modelData.act === "close" ? "white" : bar.th.muted
                }
                MouseArea {
                    id: capMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: {
                        if (cap.modelData.act === "min") bar.window.showMinimized();
                        else if (cap.modelData.act === "max") bar.window.toggleMaximized();
                        else bar.window.close();
                    }
                }
            }
        }
    }
}
