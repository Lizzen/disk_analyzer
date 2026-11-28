import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L

// Riesgos: alertas del detector (ejecutables en temporales, archivos raros,
// carpetas que crecen demasiado, duplicados).
Item {
    id: page
    signal askAssistant(var risk)
    readonly property var th: Theme.t
    readonly property var info: Scan.info
    readonly property var risks: Scan.risks

    function sevColor(s) { return s === "high" ? th.danger : s === "medium" ? th.warn : th.muted; }
    function sevLabel(s) { return s === "high" ? "Alta" : s === "medium" ? "Media" : "Baja"; }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 26
        anchors.topMargin: 22
        spacing: 16

        PageHeader {
            Layout.fillWidth: true
            title: "Riesgos"
            subtitle: page.risks.length
                ? page.risks.length + (page.risks.length === 1 ? " aviso" : " avisos") + " tras el último análisis"
                  + (page.info.riskHigh ? ", <b>" + page.info.riskHigh + " de prioridad alta</b>" : "") + "."
                : ""
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ListView {
                id: list
                anchors.fill: parent
                clip: true
                spacing: 10
                model: page.risks
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { visible: size < 1.0; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: page.th.line2 } }

                delegate: Rectangle {
                    id: card
                    required property var modelData
                    readonly property var r: modelData
                    readonly property color sev: page.sevColor(r.severity)
                    width: list.width
                    height: col.implicitHeight + 30
                    radius: 12
                    color: page.th.surface
                    border.color: page.th.line

                    Rectangle { x: 0; y: 14; width: 3; height: parent.height - 28; radius: 1.5; color: card.sev }

                    ColumnLayout {
                        id: col
                        x: 20; y: 15
                        width: parent.width - 40
                        spacing: 8

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            Icon { d: L.ICON.warn; color: card.sev }
                            Text {
                                text: card.r.title
                                color: page.th.text
                                font.pixelSize: 15
                                font.weight: Font.DemiBold
                                Layout.fillWidth: true
                                wrapMode: Text.WordWrap
                            }
                            Rectangle {
                                implicitWidth: sevText.implicitWidth + 16
                                implicitHeight: 22
                                radius: 11
                                color: "transparent"
                                border.color: card.sev
                                Text { id: sevText; anchors.centerIn: parent; text: "Prioridad " + page.sevLabel(card.r.severity).toLowerCase(); color: card.sev; font.pixelSize: 11 }
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: card.r.description
                            color: page.th.muted
                            wrapMode: Text.WordWrap
                            lineHeight: 1.25
                        }
                        Repeater {
                            model: card.r.files.slice(0, 5)
                            delegate: RowLayout {
                                required property string modelData
                                Layout.fillWidth: true
                                spacing: 8
                                Rectangle { width: 4; height: 4; radius: 2; color: page.th.dim }
                                Text {
                                    Layout.fillWidth: true
                                    text: Fmt.shortPath(modelData)
                                    color: page.th.text
                                    font.pixelSize: 12
                                    elide: Text.ElideMiddle
                                }
                                Text {
                                    text: "Mostrar"
                                    color: page.th.accentText
                                    font.pixelSize: 12
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Scan.openInExplorer(modelData) }
                                }
                            }
                        }
                        RowLayout {
                            Layout.topMargin: 4
                            spacing: 8
                            Text {
                                visible: card.r.size > 0
                                text: Fmt.size(card.r.size) + " afectados"
                                color: page.th.dim
                                font.pixelSize: 12
                                Layout.fillWidth: true
                            }
                            Item { Layout.fillWidth: card.r.size <= 0 }
                            Button2 {
                                compact: true
                                visible: card.r.path !== ""
                                icon: L.ICON.open
                                text: "Abrir ubicación"
                                onClicked: Scan.openInExplorer(card.r.path)
                            }
                            Button2 {
                                compact: true
                                kind: "primary"
                                icon: L.ICON.spark
                                text: "Preguntar al asistente"
                                onClicked: page.askAssistant(card.r)
                            }
                        }
                    }
                }
            }

            Column {
                anchors.centerIn: parent
                visible: list.count === 0
                spacing: 8
                Icon {
                    anchors.horizontalCenter: parent.horizontalCenter
                    d: page.info.hasResult ? L.ICON.check : L.ICON.warn
                    size: 28
                    color: page.info.hasResult ? page.th.cats["Desarrollo (compilados)"] : page.th.dim
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    color: page.th.muted
                    text: !page.info.root ? "Analiza una unidad para buscar riesgos"
                        : page.info.scanning ? "Los avisos aparecen al terminar el análisis"
                        : "No se ha encontrado nada preocupante"
                }
            }
        }
    }
}
