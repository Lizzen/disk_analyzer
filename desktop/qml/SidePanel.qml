import QtQuick
import QtQuick.Layouts
import "labels.js" as L

// Columna derecha: espacio recuperable y sugerencia del asistente.
Rectangle {
    id: side
    signal openCleanup()
    signal showOld()
    signal askAssistant()
    signal collapse()
    readonly property var th: Theme.t
    readonly property var info: Scan.info
    property real dismissedAt: -1
    readonly property real temp: Math.max(0, info.tempBytes)
    readonly property real recoverable: info.cacheBytes + temp + info.dupBytes
    readonly property real maxItem: Math.max(1, info.cacheBytes, temp, info.dupBytes)

    color: th.side
    Rectangle { width: 1; height: parent.height; color: side.th.line }

    component Recover: ColumnLayout {
        id: rec
        property string label
        property real bytes
        property color barColor
        property bool pending: false
        Layout.fillWidth: true
        spacing: 5
        RowLayout {
            Layout.fillWidth: true
            Text { text: rec.label; color: side.th.muted; Layout.fillWidth: true; elide: Text.ElideRight }
            Text {
                text: rec.pending ? "calculando…" : Fmt.size(rec.bytes)
                color: rec.pending ? side.th.dim : side.th.text
                font.weight: Font.Medium
            }
        }
        Rectangle {
            Layout.fillWidth: true
            height: 4
            radius: 2
            color: side.th.track
            Rectangle {
                width: parent.width * (rec.pending ? 0 : rec.bytes / side.maxItem)
                height: parent.height
                radius: 2
                color: rec.barColor
                Behavior on width { NumberAnimation { duration: 400; easing.type: Easing.OutCubic } }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 20
        anchors.topMargin: 22
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Text { text: "Espacio recuperable"; color: side.th.text; font.weight: Font.DemiBold; Layout.fillWidth: true }
            Rectangle {
                width: 26; height: 26; radius: 6
                color: collapseMouse.containsMouse ? side.th.raised : "transparent"
                Icon { anchors.centerIn: parent; d: L.ICON.panelRight; size: 15; color: side.th.muted }
                MouseArea {
                    id: collapseMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: side.collapse()
                }
            }
        }
        Text {
            Layout.topMargin: 6
            text: side.info.hasResult ? Fmt.size(side.recoverable) : "—"
            color: side.th.text
            font.family: "Segoe UI Variable Display"
            font.pixelSize: 34
            font.weight: Font.Light
            font.letterSpacing: -1
        }
        Text {
            Layout.topMargin: 2
            Layout.bottomMargin: 14
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: side.info.hasResult ? "sin tocar tus archivos personales" : "aparece al terminar el análisis"
            color: side.th.muted
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 11
            visible: side.info.hasResult
            Recover { label: "Dependencias y cachés de proyectos"; bytes: side.info.cacheBytes; barColor: side.th.cats["Desarrollo (compilados)"] }
            Recover { label: "Temporales y caché de navegadores"; bytes: side.temp; pending: side.info.tempBytes < 0; barColor: side.th.cats["Temporales/Cache"] }
            Recover { label: "Posibles duplicados"; bytes: side.info.dupBytes; barColor: side.th.cats["Otros"] }
        }

        Button2 {
            Layout.fillWidth: true
            Layout.topMargin: 16
            kind: "primary"
            text: "Revisar limpieza"
            visible: side.info.hasResult
            onClicked: side.openCleanup()
        }

        // ── asistente ──
        Rectangle {
            Layout.fillWidth: true
            Layout.topMargin: 18
            implicitHeight: aiCol.implicitHeight + 28
            radius: 10
            color: side.th.surface
            border.color: side.th.line2
            visible: side.dismissedAt !== side.info.finishedAt

            ColumnLayout {
                id: aiCol
                anchors.fill: parent
                anchors.margins: 14
                spacing: 8
                RowLayout {
                    spacing: 8
                    Rectangle {
                        width: 20; height: 20; radius: 6
                        color: side.th.accent
                        Icon { anchors.centerIn: parent; d: L.ICON.spark; size: 12; stroke: 1.3; color: side.th.onAccent }
                    }
                    Text { text: "Asistente"; color: side.th.text; font.weight: Font.DemiBold }
                }
                Text {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    textFormat: Text.StyledText
                    lineHeight: 1.25
                    color: side.th.muted
                    readonly property var ins: side.info.insight
                    text: side.info.scanning ? "Estoy mirando tu disco. Cuando termine te diré qué puedes borrar sin riesgo."
                        : !side.info.hasResult ? "Analiza una unidad y te diré qué puedes borrar sin riesgo."
                        : ins ? "<font color='" + side.th.text + "'><b>" + (ins.partial ? "Más de " : "") + Fmt.count(ins.count)
                                + (ins.count === 1 ? " archivo grande" : " archivos grandes") + "</b></font> que no abres desde hace más de 6 meses ocupan "
                                + "<font color='" + side.th.text + "'><b>" + Fmt.size(ins.bytes) + "</b></font>. Revísalos antes de comprar más disco."
                        : "No hay archivos grandes olvidados. Tu disco está bastante ordenado."
                }
                RowLayout {
                    visible: !!side.info.insight && side.info.hasResult && !side.info.scanning
                    spacing: 8
                    Button2 { compact: true; text: "Ver archivos"; onClicked: side.showOld() }
                    Button2 { compact: true; kind: "flat"; text: "Ignorar"; onClicked: side.dismissedAt = side.info.finishedAt }
                }
            }
        }

        Item { Layout.fillHeight: true }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 38
            radius: 8
            color: askMouse.containsMouse ? side.th.surface : "transparent"
            border.color: side.th.line2
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 11
                anchors.rightMargin: 9
                Text { text: "Pregunta sobre tu disco"; color: side.th.dim; Layout.fillWidth: true }
                KeyCap { text: "Ctrl K" }
            }
            MouseArea {
                id: askMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: side.askAssistant()
            }
        }
    }
}
