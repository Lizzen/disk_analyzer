import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L

// Duplicados: grupos con mismo nombre y tamaño; se puede comprobar el contenido
// y marcar las copias sobrantes para mandarlas a la papelera.
Item {
    id: page
    signal requestTrash(var paths, real bytes)
    signal askAi(var group)
    readonly property var th: Theme.t
    readonly property var info: Scan.info
    readonly property var groups: Scan.duplicates
    property bool showPrograms: false
    readonly property int programCount: groups.filter(g => g.program).length
    readonly property var shown: groups.filter(g => showPrograms || !g.program)
    property var marks: ({})            // ruta -> tamaño
    property var expanded: ({})         // primera ruta del grupo -> true
    readonly property int markedCount: Object.keys(marks).length
    readonly property real markedBytes: Object.values(marks).reduce((a, b) => a + b, 0)

    Connections {
        target: Scan
        function onPathsRemoved(paths) {
            var m = Object.assign({}, page.marks);
            paths.forEach(p => delete m[p]);
            page.marks = m;
        }
    }

    function toggle(path, size) {
        var m = Object.assign({}, marks);
        if (m[path] !== undefined) delete m[path]; else m[path] = size;
        marks = m;
    }
    // Con "Solo algunas iguales" se marcan las sobrantes de cada conjunto idéntico;
    // las copias con contenido distinto no se tocan.
    function markExtras(group) {
        var m = Object.assign({}, marks);
        var sets = group.verified === "partial" ? group.sameSets : [group.paths];
        group.paths.forEach(p => delete m[p]);
        sets.forEach(set => set.forEach((p, i) => { if (i > 0) m[p] = group.size; }));
        marks = m;
        var e = Object.assign({}, expanded); e[group.paths[0]] = true; expanded = e;
    }
    function isDistinct(group, path) {
        return group.verified === "partial" && !group.sameSets.some(set => set.indexOf(path) >= 0);
    }
    function isKept(group, path) {
        if (group.verified === "partial")
            return group.sameSets.some(set => set[0] === path);
        return group.paths[0] === path;
    }
    function toggleExpanded(group) {
        var e = Object.assign({}, expanded);
        e[group.paths[0]] = !e[group.paths[0]];
        expanded = e;
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 26
        anchors.topMargin: 22
        spacing: 16

        PageHeader {
            Layout.fillWidth: true
            title: "Duplicados"
            subtitle: page.groups.length
                ? Fmt.count(page.info.dupGroups) + " grupos de tus archivos con el mismo nombre y tamaño ocupan <b>"
                  + Fmt.size(page.info.dupBytes) + "</b> de más. Comprueba el contenido antes de borrar."
                : ""
            Button2 {
                visible: page.programCount > 0
                compact: true
                kind: "flat"
                text: (page.showPrograms ? "Ocultar" : "Mostrar") + " archivos de programas y aplicaciones (" + Fmt.count(page.programCount) + ")"
                onClicked: page.showPrograms = !page.showPrograms
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ListView {
                id: list
                anchors.fill: parent
                clip: true
                spacing: 8
                model: page.shown
                boundsBehavior: Flickable.StopAtBounds
                bottomMargin: page.markedCount > 0 ? 70 : 8
                ScrollBar.vertical: ScrollBar { visible: size < 1.0; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: page.th.line2 } }

                delegate: Rectangle {
                    id: card
                    required property var modelData
                    required property int index
                    readonly property var g: modelData
                    readonly property bool open: !!page.expanded[g.paths[0]]
                    width: list.width
                    height: col.implicitHeight + 24
                    radius: 10
                    color: page.th.surface
                    border.color: page.th.line

                    ColumnLayout {
                        id: col
                        x: 14; y: 12
                        width: parent.width - 28
                        spacing: 10

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 12
                            Rectangle {
                                width: 26; height: 26; radius: 6
                                color: toggleMouse.containsMouse ? page.th.raised : "transparent"
                                Icon { anchors.centerIn: parent; d: card.open ? L.ICON.chevDown : L.ICON.chevRight; size: 14; color: page.th.muted }
                                MouseArea { id: toggleMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: page.toggleExpanded(card.g) }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text { text: card.g.name; color: page.th.text; font.weight: Font.DemiBold; elide: Text.ElideMiddle; Layout.fillWidth: true }
                                Text {
                                    text: card.g.program
                                        ? card.g.count + " copias de " + Fmt.size(card.g.size) + ". Archivo de un programa o de sus datos: cada aplicación usa su copia, no lo borres"
                                        : card.g.count + " copias de " + Fmt.size(card.g.size)
                                    color: card.g.program ? page.th.warn : page.th.muted
                                    font.pixelSize: 12
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }
                            }
                            // estado de la comprobación
                            Rectangle {
                                visible: !card.g.program
                                readonly property var st: ({
                                    "": { t: "Sin comprobar", c: page.th.dim },
                                    "checking": { t: "Comprobando…", c: page.th.muted },
                                    "same": { t: "Contenido idéntico", c: page.th.cats["Desarrollo (compilados)"] },
                                    "partial": { t: "Solo algunas iguales", c: page.th.warn },
                                    "different": { t: "Contenido distinto", c: page.th.danger }
                                })[card.g.verified] || { t: "", c: page.th.dim }
                                implicitWidth: stText.implicitWidth + 16
                                implicitHeight: 22
                                radius: 11
                                color: "transparent"
                                border.color: st.c
                                Text { id: stText; anchors.centerIn: parent; text: parent.st.t; color: parent.st.c; font.pixelSize: 11 }
                            }
                            Button2 {
                                compact: true
                                visible: card.g.verified === "" && !card.g.program
                                text: "Comprobar contenido"
                                onClicked: Scan.verifyDuplicateGroup(card.g.paths)
                            }
                            Button2 {
                                compact: true
                                visible: !card.g.program
                                text: "Marcar copias sobrantes"
                                enabled2: card.g.verified !== "different" && card.g.verified !== "checking"
                                onClicked: page.markExtras(card.g)
                            }
                            Button2 {
                                compact: true
                                icon: L.ICON.spark
                                text: "IA"
                                tip: "Preguntar al asistente por estas copias"
                                onClicked: page.askAi(card.g)
                            }
                            Text {
                                Layout.preferredWidth: 90
                                horizontalAlignment: Text.AlignRight
                                text: Fmt.size(card.g.waste)
                                color: page.th.text
                                font.pixelSize: 14
                                font.weight: Font.DemiBold
                            }
                        }

                        Repeater {
                            model: card.open ? card.g.paths : []
                            delegate: RowLayout {
                                required property string modelData
                                required property int index
                                Layout.fillWidth: true
                                Layout.leftMargin: 38
                                spacing: 10
                                Check {
                                    visible: !card.g.program
                                    checked: page.marks[modelData] !== undefined
                                    onToggled: page.toggle(modelData, card.g.size)
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: Fmt.shortPath(modelData)
                                    color: page.marks[modelData] !== undefined ? page.th.text : page.th.muted
                                    elide: Text.ElideMiddle
                                }
                                Text {
                                    visible: !card.g.program && (page.isKept(card.g, modelData) || page.isDistinct(card.g, modelData))
                                    text: page.isDistinct(card.g, modelData) ? "contenido distinto" : "se conserva"
                                    color: page.isDistinct(card.g, modelData) ? page.th.warn : page.th.dim
                                    font.pixelSize: 11
                                }
                                Rectangle {
                                    width: 26; height: 26; radius: 6
                                    color: openMouse.containsMouse ? page.th.raised : "transparent"
                                    Icon { anchors.centerIn: parent; d: L.ICON.open; size: 13; color: page.th.muted }
                                    MouseArea {
                                        id: openMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        ToolTip.visible: containsMouse; ToolTip.delay: 400; ToolTip.text: "Mostrar en el " + Plat.t.fileManager
                                        onClicked: Scan.openInExplorer(modelData)
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: list.count === 0
                color: page.th.muted
                text: !page.info.root ? "Analiza una unidad para buscar duplicados"
                    : page.info.scanning ? "Los duplicados aparecen al terminar el análisis"
                    : page.programCount > 0 ? "Solo hay duplicados de archivos de programas, que no conviene borrar"
                    : "No se han encontrado duplicados de más de 1 MB"
            }

            // barra flotante de acción
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                anchors.bottomMargin: page.markedCount > 0 ? 14 : -60
                Behavior on anchors.bottomMargin { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                visible: anchors.bottomMargin > -50
                width: dupAction.implicitWidth + 24
                height: 48
                radius: 10
                color: page.th.raised
                border.color: page.th.line2
                RowLayout {
                    id: dupAction
                    anchors.centerIn: parent
                    spacing: 14
                    Text {
                        textFormat: Text.StyledText
                        color: page.th.text
                        text: "<b>" + page.markedCount + (page.markedCount === 1 ? " copia marcada" : " copias marcadas") + "</b>&nbsp;&nbsp;<font color='"
                              + page.th.muted + "'>" + Fmt.size(page.markedBytes) + "</font>"
                        Layout.leftMargin: 4
                    }
                    Button2 { kind: "flat"; compact: true; text: "Desmarcar"; onClicked: page.marks = ({}) }
                    Button2 {
                        kind: "danger"; compact: true; text: "Mover a la papelera"
                        onClicked: page.requestTrash(Object.keys(page.marks), page.markedBytes)
                    }
                }
            }
        }
    }
}
