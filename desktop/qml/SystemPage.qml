import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L

// Sistema: equipo, CPU, RAM, GPU, discos físicos y procesos.
Item {
    id: page
    readonly property var th: Theme.t
    readonly property var si: System.info
    readonly property var live: System.live
    readonly property var machine: si.machine || ({})
    readonly property var cpu: si.cpu || ({})
    readonly property var ram: si.ram || ({})
    readonly property var gpus: si.gpus || []

    function uptime(sec) {
        if (!sec) return "—";
        var d = Math.floor(sec / 86400), h = Math.floor(sec % 86400 / 3600), m = Math.floor(sec % 3600 / 60);
        return (d ? d + " d " : "") + h + " h " + m + " min";
    }
    function val(v, suffix) { return v === null || v === undefined || v === "" ? "—" : v + (suffix || ""); }
    function loadColor(p) { return p >= 85 ? th.danger : p >= 60 ? th.warn : th.accentText; }
    function healthColor(h) { return h === "Good" ? th.cats["Desarrollo (compilados)"] : h === "Caution" ? th.warn : h === "Bad" ? th.danger : th.muted; }
    function healthText(h) { return h === "Good" ? "Buen estado" : h === "Caution" ? "Precaución" : h === "Bad" ? "Fallando" : "Desconocido"; }

    component Card: Rectangle {
        id: card
        property string title
        property string icon: ""
        default property alias content: body.data
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignTop
        implicitHeight: cardCol.implicitHeight + 32
        radius: 12
        color: page.th.surface
        border.color: page.th.line
        ColumnLayout {
            id: cardCol
            x: 18; y: 16
            width: parent.width - 36
            spacing: 12
            Text { text: card.title; color: page.th.text; font.pixelSize: 15; font.weight: Font.DemiBold }
            ColumnLayout { id: body; Layout.fillWidth: true; spacing: 8 }
        }
    }

    component Field: RowLayout {
        property string label
        property string value
        Layout.fillWidth: true
        spacing: 10
        Text { text: parent.label; color: page.th.muted; Layout.preferredWidth: 130 }
        Text { text: parent.value; color: page.th.text; Layout.fillWidth: true; elide: Text.ElideRight }
    }

    component Meter: ColumnLayout {
        id: meter
        property string label
        property string value
        property real pct
        Layout.fillWidth: true
        spacing: 5
        RowLayout {
            Layout.fillWidth: true
            Text { text: meter.label; color: page.th.muted; Layout.fillWidth: true }
            Text { text: meter.value; color: page.th.text; font.weight: Font.Medium }
        }
        SizeBar { Layout.fillWidth: true; implicitHeight: 6; frac: meter.pct / 100; fill: page.loadColor(meter.pct) }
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
                title: "Sistema"
                subtitle: System.loading ? "Leyendo la información del equipo…"
                        : (page.machine.manufacturer || "") + " " + (page.machine.model || "")
                Button2 {
                    compact: true
                    icon: L.ICON.refresh
                    text: System.loading ? "Actualizando…" : "Actualizar"
                    enabled2: !System.loading
                    onClicked: System.refresh()
                }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: page.width > 1100 ? 3 : 2
                columnSpacing: 16
                rowSpacing: 16

                Card {
                    title: "Procesador"
                    Text { text: page.val(page.cpu.name); color: page.th.text; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    Meter {
                        label: "Uso"
                        value: Math.round(page.live.cpu) + " %"
                        pct: page.live.cpu
                    }
                    // uso por núcleo
                    Flow {
                        Layout.fillWidth: true
                        spacing: 3
                        Repeater {
                            model: page.live.perCore || []
                            delegate: Rectangle {
                                required property real modelData
                                width: 10; height: 26; radius: 2
                                color: page.th.track
                                Rectangle {
                                    anchors.bottom: parent.bottom
                                    width: parent.width
                                    height: parent.height * modelData / 100
                                    radius: 2
                                    color: page.loadColor(modelData)
                                    Behavior on height { NumberAnimation { duration: 400 } }
                                }
                            }
                        }
                    }
                    Field { label: "Núcleos / hilos"; value: page.val(page.cpu.cores) + " / " + page.val(page.cpu.threads) }
                    Field { label: "Frecuencia"; value: page.cpu.current_mhz ? (page.cpu.current_mhz / 1000).toFixed(2).replace(".", ",") + " GHz" : "—" }
                    Field { label: "Temperatura"; value: page.cpu.temperature ? page.cpu.temperature + " °C" : "No disponible" }
                }

                Card {
                    title: "Memoria RAM"
                    Meter {
                        label: Fmt.size(page.live.ramUsed) + " de " + Fmt.size(page.live.ramTotal)
                        value: Math.round(page.live.ram) + " %"
                        pct: page.live.ram
                    }
                    Repeater {
                        model: page.ram.slots || []
                        delegate: Field {
                            required property var modelData
                            required property int index
                            label: "Módulo " + (index + 1)
                            value: Fmt.size(modelData.capacity) + " " + modelData.type + (modelData.speed_mhz ? " a " + modelData.speed_mhz + " MHz" : "")
                                   + (modelData.manufacturer && modelData.manufacturer !== "—" ? ", " + modelData.manufacturer.trim() : "")
                        }
                    }
                }

                Card {
                    title: "Equipo"
                    Field { label: "Sistema"; value: page.val(page.machine.os) }
                    Field { label: "Versión"; value: page.val(page.machine.os_version) + (page.machine.os_build ? " (compilación " + page.machine.os_build + ")" : "") }
                    Field { label: "Fabricante"; value: page.val(page.machine.manufacturer) }
                    Field { label: "Modelo"; value: page.val(page.machine.model) }
                    Field { label: "BIOS"; value: page.val(page.machine.bios_version) }
                    Field { label: "Encendido desde hace"; value: page.uptime(page.machine.uptime_sec) }
                }

                Repeater {
                    model: page.gpus
                    delegate: Card {
                        required property var modelData
                        title: "Gráfica"
                        Text { text: modelData.name; color: page.th.text; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                        Meter {
                            label: "Uso 3D"
                            value: (modelData.utilization_pct || 0) + " %"
                            pct: modelData.utilization_pct || 0
                        }
                        Field { label: "Memoria"; value: modelData.vram_bytes ? Fmt.size(modelData.vram_bytes) : "—" }
                        Field { label: "Memoria en uso"; value: modelData.vram_used_bytes ? Fmt.size(modelData.vram_used_bytes) : "—" }
                        Field { label: "Temperatura"; value: modelData.temperature ? modelData.temperature + " °C" : "No disponible" }
                        Field { label: "Resolución"; value: page.val(modelData.resolution) }
                        Field { label: "Controlador"; value: page.val(modelData.driver) }
                    }
                }

                Repeater {
                    model: System.disks
                    delegate: Card {
                        required property var modelData
                        readonly property var d: modelData
                        title: "Disco " + (d.is_boot ? "del sistema" : d.device_id)
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: d.model; color: page.th.text; Layout.fillWidth: true; elide: Text.ElideRight }
                            Rectangle {
                                implicitWidth: hText.implicitWidth + 16
                                implicitHeight: 22
                                radius: 11
                                color: "transparent"
                                border.color: page.healthColor(d.health)
                                Text { id: hText; anchors.centerIn: parent; text: page.healthText(d.health); color: page.healthColor(d.health); font.pixelSize: 11 }
                            }
                        }
                        Meter {
                            visible: !!d.disk_usage
                            label: d.disk_usage ? Fmt.size(d.disk_usage.used) + " usados de " + Fmt.size(d.disk_usage.total) : ""
                            value: d.disk_usage ? Math.round(d.disk_usage.pct) + " %" : ""
                            pct: d.disk_usage ? d.disk_usage.pct : 0
                        }
                        Field { label: "Tipo"; value: page.val(d.media_type) + ", " + page.val(d.bus_type) }
                        Field { label: "Capacidad"; value: Fmt.size(d.size_bytes) }
                        Field { label: "Temperatura"; value: d.temperature ? d.temperature + " °C" : "No disponible" }
                        Field { label: "Horas encendido"; value: d.power_on_hours ? Fmt.count(d.power_on_hours) + " h" : "No disponible" }
                        Field { label: "Desgaste"; value: d.wear_pct !== null && d.wear_pct !== undefined ? d.wear_pct + " %" : "No disponible" }
                    }
                }
            }

            // ── procesos ──
            Card {
                title: "Procesos que más memoria usan"
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "Nombre"; color: page.th.dim; font.pixelSize: 12; Layout.fillWidth: true }
                    Text { text: "PID"; color: page.th.dim; font.pixelSize: 12; Layout.preferredWidth: 70; horizontalAlignment: Text.AlignRight }
                    Text { text: "Memoria"; color: page.th.dim; font.pixelSize: 12; Layout.preferredWidth: 90; horizontalAlignment: Text.AlignRight }
                    Button2 { compact: true; kind: "flat"; icon: L.ICON.refresh; text: "Actualizar"; onClicked: System.refreshProcesses() }
                }
                Repeater {
                    model: System.processes.slice(0, 25)
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        Text { text: modelData.name; color: page.th.text; Layout.fillWidth: true; elide: Text.ElideRight }
                        Text { text: modelData.pid; color: page.th.muted; Layout.preferredWidth: 70; horizontalAlignment: Text.AlignRight }
                        Text { text: Fmt.size(modelData.mem); color: page.th.text; Layout.preferredWidth: 90; horizontalAlignment: Text.AlignRight; font.weight: Font.Medium }
                        Item { Layout.preferredWidth: 96 }
                    }
                }
            }
        }
    }
}
