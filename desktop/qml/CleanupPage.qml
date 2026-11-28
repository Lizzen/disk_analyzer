import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L

// Limpieza guiada: temporales del sistema, dependencias regenerables y duplicados.
Item {
    id: page
    signal requestTrash(var paths, real bytes)
    signal requestCleanTemp(var roots, real bytes)
    signal openDuplicates()
    readonly property var th: Theme.t
    readonly property var info: Scan.info
    readonly property var temp: Scan.tempGroups
    readonly property var regen: Scan.regenerable
    property var tempSel: ({})
    property var regenSel: ({})
    readonly property real tempSelBytes: temp.filter(g => tempSel[g.path]).reduce((a, g) => a + g.size, 0)
    readonly property real regenSelBytes: regen.filter(r => regenSel[r.path]).reduce((a, r) => a + r.size, 0)
    readonly property real total: Math.max(0, info.tempBytes) + info.regenBytes + info.dupBytes

    // al cambiar los resultados se olvida la selección de lo que ya no existe
    function keepExisting(sel, items) {
        var out = {};
        for (var k in sel)
            if (sel[k] && items.some(i => i.path === k)) out[k] = true;
        return out;
    }
    onTempChanged: tempSel = keepExisting(tempSel, temp)
    onRegenChanged: regenSel = keepExisting(regenSel, regen)

    function toggle(which, key) {
        var m = Object.assign({}, page[which]);
        m[key] = !m[key];
        page[which] = m;
    }
    function selectAll(which, items) {
        var m = {};
        items.forEach(i => m[i.path] = true);
        page[which] = m;
    }

    component Section: Rectangle {
        id: sec
        property string title
        property string note
        property real bytes
        property color tint
        default property alias content: body.data
        Layout.fillWidth: true
        implicitHeight: secCol.implicitHeight + 32
        radius: 12
        color: page.th.surface
        border.color: page.th.line
        ColumnLayout {
            id: secCol
            x: 18; y: 16
            width: parent.width - 36
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                Rectangle { width: 10; height: 10; radius: 5; color: sec.tint }
                Text { text: sec.title; color: page.th.text; font.pixelSize: 15; font.weight: Font.DemiBold; Layout.fillWidth: true }
                Text { text: Fmt.size(sec.bytes); color: page.th.text; font.pixelSize: 15; font.weight: Font.DemiBold }
            }
            Text { text: sec.note; color: page.th.muted; wrapMode: Text.WordWrap; Layout.fillWidth: true; visible: text !== "" }
            ColumnLayout { id: body; Layout.fillWidth: true; spacing: 4 }
        }
    }

    component PickRow: Rectangle {
        id: pr
        property bool checked
        property string label
        property string detail
        property real size
        property real maxSize: 1
        property color barColor
        property bool warn: false
        signal toggled()
        Layout.fillWidth: true
        implicitHeight: 46
        radius: 7
        color: prMouse.containsMouse ? page.th.raised : "transparent"
        MouseArea { id: prMouse; anchors.fill: parent; hoverEnabled: true; onClicked: pr.toggled() }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 8
            anchors.rightMargin: 8
            spacing: 12
            Check { checked: pr.checked; onToggled: pr.toggled() }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 3
                Text { text: pr.label; color: page.th.text; elide: Text.ElideRight; Layout.fillWidth: true }
                Text { text: pr.detail; color: pr.warn ? page.th.warn : page.th.dim; font.pixelSize: 12; elide: Text.ElideMiddle; Layout.fillWidth: true }
            }
            SizeBar { Layout.preferredWidth: 120; implicitHeight: 3; frac: pr.size / Math.max(1, pr.maxSize); fill: pr.barColor }
            Text { Layout.preferredWidth: 84; horizontalAlignment: Text.AlignRight; text: Fmt.size(pr.size); color: page.th.text; font.weight: Font.Medium }
        }
    }

    Flickable {
        anchors.fill: parent
        contentHeight: main.implicitHeight + 48
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { visible: size < 1.0; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: page.th.line2 } }

        ColumnLayout {
            id: main
            x: 26; y: 22
            width: parent.width - 52
            spacing: 16

            PageHeader {
                Layout.fillWidth: true
                title: "Limpieza"
                subtitle: page.info.hasResult
                    ? "Puedes recuperar hasta <b>" + Fmt.size(page.total) + "</b> sin tocar tus documentos, fotos ni vídeos."
                    : page.info.scanning ? "Calculando mientras se analiza el disco…" : "Analiza una unidad para ver qué se puede limpiar."
            }

            Section {
                visible: page.temp.length > 0
                title: "Temporales y caché de navegadores"
                note: "Archivos que Windows y los navegadores vuelven a crear cuando los necesitan. Se borran de forma permanente; los que estén en uso se dejan."
                bytes: Math.max(0, page.info.tempBytes)
                tint: page.th.cats["Temporales/Cache"]
                Repeater {
                    model: page.temp
                    delegate: PickRow {
                        required property var modelData
                        checked: !!page.tempSel[modelData.path]
                        label: modelData.label
                        detail: modelData.browserOpen
                            ? modelData.browser + " está abierto: ciérralo para poder vaciar su caché"
                            : Fmt.count(modelData.files) + " archivos en " + Fmt.shortPath(modelData.path)
                        warn: modelData.browserOpen
                        size: modelData.size
                        maxSize: page.temp[0].size
                        barColor: page.th.cats["Temporales/Cache"]
                        onToggled: page.toggle("tempSel", modelData.path)
                    }
                }
                RowLayout {
                    Layout.topMargin: 6
                    spacing: 8
                    Button2 { compact: true; kind: "flat"; text: "Seleccionar todo"; onClicked: page.selectAll("tempSel", page.temp) }
                    Item { Layout.fillWidth: true }
                    Button2 {
                        compact: true
                        kind: "danger"
                        enabled2: page.tempSelBytes > 0 && !page.info.scanning && page.info.busy === ""
                        text: page.info.busy !== "" ? "Vaciando…" : "Vaciar " + (page.tempSelBytes > 0 ? Fmt.size(page.tempSelBytes) : "seleccionadas")
                        onClicked: page.requestCleanTemp(page.temp.filter(g => page.tempSel[g.path]).map(g => g.path), page.tempSelBytes)
                    }
                }
            }

            Section {
                visible: page.regen.length > 0
                title: "Dependencias de proyectos"
                note: "Carpetas que se vuelven a generar con un comando (npm install, pip install…). Si un proyecto ya no lo usas, bórralas sin miedo. Van a la papelera."
                bytes: page.info.regenBytes
                tint: page.th.cats["Desarrollo (compilados)"]
                Repeater {
                    model: page.regen.slice(0, 40)
                    delegate: PickRow {
                        required property var modelData
                        checked: !!page.regenSel[modelData.path]
                        label: modelData.name + " en " + modelData.project
                        detail: modelData.hint + ". " + Fmt.shortPath(modelData.path)
                        size: modelData.size
                        maxSize: page.regen[0].size
                        barColor: page.th.cats["Desarrollo (compilados)"]
                        onToggled: page.toggle("regenSel", modelData.path)
                    }
                }
                RowLayout {
                    Layout.topMargin: 6
                    spacing: 8
                    Text {
                        visible: page.regen.length > 40
                        text: "Se muestran las 40 más grandes de " + page.regen.length
                        color: page.th.dim
                        font.pixelSize: 12
                    }
                    Item { Layout.fillWidth: true }
                    Button2 {
                        compact: true
                        kind: "danger"
                        enabled2: page.regenSelBytes > 0 && !page.info.scanning && page.info.busy === ""
                        text: page.info.busy !== "" ? "Moviendo…" : "Mover a la papelera " + (page.regenSelBytes > 0 ? Fmt.size(page.regenSelBytes) : "")
                        onClicked: page.requestTrash(page.regen.filter(r => page.regenSel[r.path]).map(r => r.path), page.regenSelBytes)
                    }
                }
            }

            Section {
                visible: page.info.dupBytes > 0
                title: "Posibles duplicados"
                note: Fmt.count(page.info.dupGroups) + " grupos de archivos con el mismo nombre y tamaño. Revísalos uno a uno antes de borrar."
                bytes: page.info.dupBytes
                tint: page.th.cats["Otros"]
                Button2 { compact: true; text: "Revisar duplicados"; icon: L.ICON.dup; onClicked: page.openDuplicates() }
            }

            Text {
                visible: page.info.hasResult && page.total === 0
                text: "No hay nada que limpiar. Tu disco está en orden."
                color: page.th.muted
            }
        }
    }
}
