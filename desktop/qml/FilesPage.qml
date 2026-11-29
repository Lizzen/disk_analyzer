import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L

// Página principal: cifra de ocupación, mapa de la unidad y archivos más grandes.
Item {
    id: page
    property var driveInfo: null
    property string hoverKey: ""
    signal requestTrash(var paths, real bytes)
    signal requestDelete(var paths, real bytes)
    signal requestScan()
    signal askAi(var item)
    signal notify(string message)

    readonly property var th: Theme.t
    readonly property var info: Scan.info
    readonly property bool scanned: info.root !== "" && driveInfo && info.root === driveInfo.root
    readonly property real total: scanned ? info.diskTotal : (driveInfo ? driveInfo.total : 0)
    readonly property real used: scanned ? info.diskUsed : (driveInfo ? driveInfo.used : 0)
    readonly property var cats: scanned ? info.categories : []
    readonly property real pending: Math.max(0, used - (scanned ? info.bytes : 0))
    readonly property alias list: list
    readonly property alias search: searchField
    readonly property real unit: mapCollapsed ? 0 : map.unit
    readonly property string highlight: hoverKey !== "" ? hoverKey : Files.category
    property bool mapCollapsed: Prefs.get("mapCollapsed") === true || Prefs.get("mapCollapsed") === "true"
    readonly property var legendItems: {
        var items = cats.slice(0, 9).map(c => ({ key: c.key, name: L.catName(c.key), bytes: c.bytes }));
        if (pending > 0)
            items.push({ key: "_pending", name: !scanned ? "Sin analizar" : info.scanning ? "Pendiente" : "Sistema y sin acceso", bytes: pending });
        items.push({ key: "_free", name: "Libre", bytes: Math.max(0, total - used) });
        return items;
    }

    function toggleMap() {
        mapCollapsed = !mapCollapsed;
        Prefs.set("mapCollapsed", mapCollapsed);
    }

    function focusList() { list.forceActiveFocus(); }

    function trashCurrentOrMarked() {
        if (Files.markedCount > 0) page.requestTrash(Files.markedPaths(), Files.markedBytes);
        else if (list.currentIndex >= 0 && list.count > 0)
            page.requestTrash([Files.pathAt(list.currentIndex)], Files.sizeAt(list.currentIndex));
    }
    function deleteCurrentOrMarked() {
        if (Files.markedCount > 0) page.requestDelete(Files.markedPaths(), Files.markedBytes);
        else if (list.currentIndex >= 0 && list.count > 0)
            page.requestDelete([Files.pathAt(list.currentIndex)], Files.sizeAt(list.currentIndex));
    }

    // ── menú contextual ──
    // Si el archivo pulsado está marcado, papelera y borrado actúan sobre todos los marcados.
    property var menuItem: null
    property string menuShotPath: ""      // solo desarrollo: captura del menú abierto
    onMenuShotPathChanged: if (menuShotPath) fileMenu.contentItem.grabToImage(r => r.saveToFile(menuShotPath))
    readonly property bool menuOnMarks: menuItem !== null && menuItem.marked && Files.markedCount > 1
    function openMenu(row, px, py) {
        if (!row) return;
        menuItem = { path: row.path, name: row.name, dir: row.dir, category: row.category, when: row.when,
                     size: Files.sizeAt(row.index), marked: row.marked };
        var p = row.mapToItem(page, px, py);
        fileMenu.popupAt(p.x, p.y);
    }
    function openMenuOnCurrent() {
        var row = list.currentItem;
        if (row) openMenu(row, 48, row.height - 6);
    }
    function parentOf(p) {
        var i = Math.max(p.lastIndexOf("\\"), p.lastIndexOf("/"));
        return i > 0 ? p.substring(0, i) : p;
    }
    function menuTargets() {
        return menuOnMarks ? { paths: Files.markedPaths(), bytes: Files.markedBytes }
                           : { paths: [menuItem.path], bytes: menuItem.size };
    }

    PopupMenu {
        id: fileMenu
        header: page.menuOnMarks ? Files.markedCount + " archivos marcados" : (page.menuItem ? page.menuItem.name : "")
        subheader: page.menuOnMarks ? Fmt.size(Files.markedBytes) + " en total"
                 : page.menuItem ? Fmt.size(page.menuItem.size) + "  ·  " + page.menuItem.dir : ""
        items: [
            { id: "open", label: "Abrir ubicación", icon: L.ICON.open, hint: "Intro" },
            { id: "ai", label: "Preguntar a la IA", icon: L.ICON.spark },
            { id: "copy", label: "Copiar ruta", icon: L.ICON.copy },
            { sep: true },
            { id: "folder", label: "Ver archivos de esta carpeta", icon: L.ICON.folder,
              enabled: page.menuItem !== null && Files.parentPath !== page.parentOf(page.menuItem.path) },
            { id: "cat", label: page.menuItem ? "Filtrar por " + L.catName(page.menuItem.category) : "",
              icon: L.ICON.filter, enabled: page.menuItem !== null && Files.category !== page.menuItem.category },
            { sep: true },
            { id: "trash", label: page.menuOnMarks ? "Mover " + Files.markedCount + " a la papelera" : "Mover a la papelera",
              icon: L.ICON.trash, hint: "Supr", enabled: !page.info.scanning },
            { id: "delete", label: page.menuOnMarks ? "Eliminar " + Files.markedCount + " para siempre" : "Eliminar permanentemente",
              icon: L.ICON.erase, hint: "Mayús+Supr", danger: true, enabled: !page.info.scanning }
        ]
        onTriggered: (id) => {
            var it = page.menuItem, t = page.menuTargets();
            if (id === "open") Scan.openInExplorer(it.path);
            else if (id === "ai") page.askAi(it);
            else if (id === "copy") { AppInfo.copyText(it.path); page.notify("Ruta copiada"); }
            else if (id === "folder") Files.setParentPath(page.parentOf(it.path));
            else if (id === "cat") Files.setCategory(it.category);
            else if (id === "trash") page.requestTrash(t.paths, t.bytes);
            else if (id === "delete") page.requestDelete(t.paths, t.bytes);
        }
        onClosed: if (page.visible) list.forceActiveFocus()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 26
        anchors.rightMargin: 26
        anchors.topMargin: 22
        spacing: 0

        // ── cifra principal ──────────────────────────────────────────
        RowLayout {
            spacing: 24
            Row {
                Layout.alignment: Qt.AlignBottom
                spacing: 6
                Text {
                    id: bigNumber
                    text: Fmt.sizeNumber(page.used)
                    color: page.th.text
                    font.family: "Segoe UI Variable Display"
                    font.pixelSize: 50
                    font.weight: Font.Light
                    font.letterSpacing: -1.5
                    lineHeight: 0.9
                }
                Text {
                    text: Fmt.sizeUnit(page.used) + " ocupados"
                    color: page.th.muted
                    font.pixelSize: 19
                    anchors.baseline: bigNumber.baseline
                }
            }
            Column {
                Layout.alignment: Qt.AlignBottom
                Layout.bottomMargin: 3
                spacing: 3
                Text {
                    textFormat: Text.StyledText
                    color: page.th.muted
                    text: "de <font color='" + page.th.text + "'><b>" + Fmt.size(page.total) + "</b></font> en "
                          + (page.driveInfo ? page.driveInfo.label : "")
                }
                Text {
                    color: page.th.muted
                    text: page.info.scanning && page.scanned
                          ? "Analizando… " + Fmt.count(page.info.files) + " archivos"
                          : page.scanned && page.info.hasResult
                            ? Fmt.count(page.info.files) + " archivos en " + Fmt.duration(page.info.elapsed)
                              + (page.info.cancelled ? " (análisis detenido)" : "")
                            : "Sin analizar todavía"
                }
            }
            Item { Layout.fillWidth: true }
            Button2 {
                Layout.alignment: Qt.AlignBottom
                kind: "flat"
                compact: true
                icon: page.mapCollapsed ? L.ICON.chevDown : L.ICON.chevUp
                text: page.mapCollapsed ? "Mostrar mapa" : "Ocultar mapa"
                onClicked: page.toggleMap()
            }
        }

        // barra fina de progreso
        Rectangle {
            Layout.fillWidth: true
            Layout.topMargin: 12
            height: 2
            radius: 1
            color: page.th.line
            opacity: page.info.scanning ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 300 } }
            Rectangle {
                height: parent.height
                radius: 1
                width: parent.width * Math.max(0.02, page.info.progress)
                color: page.th.accentText
                Behavior on width { NumberAnimation { duration: 250 } }
            }
        }

        // ── elemento de leyenda (mapa y barra) ───────────────────────
        component LegendItem: Item {
            id: lg
            required property var modelData
            property bool inline: false
            readonly property bool selectable: modelData.key.charAt(0) !== "_"
            readonly property bool dimmed: page.highlight !== "" && page.highlight !== modelData.key
            implicitHeight: 20
            implicitWidth: lgRow.implicitWidth
            opacity: dimmed ? 0.45 : 1
            RowLayout {
                id: lgRow
                anchors.fill: parent
                spacing: 8
                Item {
                    readonly property real sz: lg.modelData.key === "_pending" ? 5 : 9
                    Layout.preferredWidth: 9
                    Layout.preferredHeight: 9
                    Rectangle {
                        anchors.centerIn: parent
                        width: parent.sz; height: parent.sz; radius: parent.sz / 2
                        color: lg.modelData.key === "_free" ? "transparent"
                             : lg.modelData.key === "_pending" ? page.th.muted : page.th.cats[lg.modelData.key]
                        border.width: lg.modelData.key === "_free" ? 1.5 : 0
                        border.color: page.th.free
                    }
                }
                Text {
                    text: lg.modelData.name
                    color: page.highlight === lg.modelData.key ? page.th.text : page.th.muted
                    Layout.fillWidth: !lg.inline
                    elide: Text.ElideRight
                }
                Text {
                    text: Fmt.size(lg.modelData.bytes)
                    color: page.th.text
                    font.features: { "tnum": 1 }
                }
            }
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: lg.selectable ? Qt.PointingHandCursor : Qt.ArrowCursor
                onEntered: page.hoverKey = lg.modelData.key
                onExited: page.hoverKey = ""
                onClicked: if (lg.selectable) Files.setCategory(Files.category === lg.modelData.key ? "" : lg.modelData.key)
            }
        }

        // ── mapa de puntos y leyenda en dos columnas ─────────────────
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 10
            spacing: 28
            visible: !page.mapCollapsed

            UnitMap {
                id: map
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                categories: page.cats
                total: page.total
                used: page.used
                highlight: page.highlight
                onHovered: (k) => page.hoverKey = k
                onPicked: (k) => Files.setCategory(Files.category === k ? "" : k)

                // globo con el detalle del punto bajo el ratón
                Rectangle {
                    id: tip
                    visible: page.hoverKey !== "" && mapHoverActive
                    property bool mapHoverActive: false
                    readonly property var cat: page.cats.find(c => c.key === page.hoverKey)
                    x: Math.min(map.hoverPos.x + 14, map.width - width)
                    y: Math.max(-8, map.hoverPos.y - height - 10)
                    z: 5
                    width: tipCol.implicitWidth + 22
                    height: tipCol.implicitHeight + 16
                    radius: 8
                    color: page.th.raised
                    border.color: page.th.line2
                    Column {
                        id: tipCol
                        anchors.centerIn: parent
                        spacing: 2
                        Text {
                            color: page.th.text
                            font.weight: Font.DemiBold
                            text: page.hoverKey === "_free" ? "Libre, " + Fmt.size(page.total - page.used)
                                : page.hoverKey === "_pending" ? (!page.scanned ? "Sin analizar, " : page.info.scanning ? "Pendiente de analizar, " : "Sistema y sin acceso, ") + Fmt.size(page.pending)
                                : tip.cat ? L.catName(tip.cat.key) + ", " + Fmt.size(tip.cat.bytes) : ""
                        }
                        Text {
                            color: page.th.muted
                            font.pixelSize: 12
                            text: tip.cat ? Fmt.count(tip.cat.files) + " archivos. Pulsa para filtrar la lista"
                                : page.hoverKey === "_pending" && page.scanned && !page.info.scanning ? "Carpetas de Windows, archivos del sistema y otros usuarios" : ""
                            visible: text !== ""
                        }
                    }
                }
                HoverHandler { onHoveredChanged: tip.mapHoverActive = hovered }
            }

            GridLayout {
                Layout.fillWidth: false
                Layout.preferredWidth: 400
                Layout.alignment: Qt.AlignTop
                columns: 2
                columnSpacing: 26
                rowSpacing: 3
                Repeater {
                    model: page.legendItems
                    delegate: LegendItem { Layout.fillWidth: true }
                }
            }
        }

        // ── vista plegada: barra apilada y leyenda en línea ──────────
        ColumnLayout {
            Layout.fillWidth: true
            Layout.topMargin: 12
            spacing: 10
            visible: page.mapCollapsed

            Item {
                id: strip
                Layout.fillWidth: true
                implicitHeight: 10
                readonly property real denom: Math.max(1, page.total)
                Row {
                    anchors.fill: parent
                    spacing: 2
                    Repeater {
                        model: page.legendItems
                        delegate: Rectangle {
                            required property var modelData
                            readonly property bool dimmed: page.highlight !== "" && page.highlight !== modelData.key
                            width: Math.max(0, strip.width * modelData.bytes / strip.denom - 2)
                            height: strip.height
                            radius: 3
                            visible: width >= 1
                            color: modelData.key === "_free" ? "transparent"
                                 : modelData.key === "_pending" ? page.th.line2 : page.th.cats[modelData.key]
                            border.width: modelData.key === "_free" ? 1 : 0
                            border.color: page.th.free
                            opacity: dimmed ? 0.25 : 1
                            Behavior on width { NumberAnimation { duration: 300 } }
                            MouseArea {
                                anchors.fill: parent
                                hoverEnabled: true
                                onEntered: page.hoverKey = parent.modelData.key
                                onExited: page.hoverKey = ""
                                onClicked: if (parent.modelData.key.charAt(0) !== "_")
                                    Files.setCategory(Files.category === parent.modelData.key ? "" : parent.modelData.key)
                            }
                        }
                    }
                }
            }
            Flow {
                Layout.fillWidth: true
                spacing: 18
                Repeater {
                    model: page.legendItems
                    delegate: LegendItem { inline: true }
                }
            }
        }

        // ── barra de herramientas ────────────────────────────────────
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 22
            Layout.bottomMargin: 8
            spacing: 10

            Text {
                text: Files.parentPath !== "" ? "Archivos en " + (Files.parentPath.split(/[\\\/]/).pop() || Files.parentPath)
                    : Files.category !== "" ? L.catName(Files.category)
                    : Files.oldOnly ? "Sin abrir en 6 meses" : "Archivos más grandes"
                color: page.th.text
                font.pixelSize: 15
                font.weight: Font.DemiBold
            }
            Text {
                visible: page.info.hasResult || page.info.scanning
                text: Fmt.count(Files.total) + " archivos"
                color: page.th.dim
                font.pixelSize: 12
                Layout.alignment: Qt.AlignBaseline
            }
            Repeater {
                model: (Files.parentPath !== "" ? [{ id: "dir", label: Fmt.shortPath(Files.parentPath) }] : [])
                       .concat(Files.category !== "" ? [{ id: "cat", label: L.catName(Files.category) }] : [])
                       .concat(Files.oldOnly ? [{ id: "old", label: "Sin abrir en 6 meses" }] : [])
                delegate: Rectangle {
                    id: chip
                    required property var modelData
                    implicitWidth: chipRow.implicitWidth + 16
                    implicitHeight: 24
                    radius: 12
                    color: page.th.raised
                    Row {
                        id: chipRow
                        anchors.centerIn: parent
                        spacing: 6
                        Text { text: chip.modelData.label; color: page.th.text; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
                        Icon { d: L.ICON.close; size: 10; stroke: 1.6; color: page.th.muted; anchors.verticalCenter: parent.verticalCenter }
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: chip.modelData.id === "cat" ? Files.setCategory("")
                                 : chip.modelData.id === "dir" ? Files.setParentPath("") : Files.setOldOnly(false)
                    }
                }
            }

            Item { Layout.fillWidth: true }

            Rectangle {
                Layout.preferredWidth: 260
                Layout.preferredHeight: 32
                radius: 7
                color: "transparent"
                border.width: 1
                border.color: searchField.activeFocus ? page.th.curRing : page.th.line2
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 10
                    anchors.rightMargin: 8
                    spacing: 8
                    Icon { d: L.ICON.search; size: 13; stroke: 1.6; color: page.th.dim }
                    TextField {
                        id: searchField
                        Layout.fillWidth: true
                        placeholderText: "Filtrar por nombre o ruta"
                        placeholderTextColor: page.th.dim
                        color: page.th.text
                        selectionColor: page.th.curRing
                        background: null
                        leftPadding: 0
                        font.pixelSize: 13
                        onTextChanged: searchDebounce.restart()
                        Keys.onEscapePressed: { text = ""; page.focusList(); }
                        Keys.onDownPressed: page.focusList()
                        Keys.onReturnPressed: page.focusList()
                    }
                    KeyCap { text: "/"; visible: !searchField.activeFocus && searchField.text === "" }
                }
                Timer { id: searchDebounce; interval: 220; onTriggered: Files.setQuery(searchField.text) }
            }

            Rectangle {
                Layout.preferredHeight: 32
                implicitWidth: segRow.implicitWidth
                radius: 7
                color: "transparent"
                border.width: 1
                border.color: page.th.line2
                clip: true
                Row {
                    id: segRow
                    Repeater {
                        model: [{ id: "size", label: "Tamaño" }, { id: "old", label: "Antigüedad" }, { id: "name", label: "Nombre" }]
                        delegate: Rectangle {
                            id: seg
                            required property var modelData
                            width: segText.implicitWidth + 22
                            height: 32
                            color: Files.sort === modelData.id ? page.th.raised : "transparent"
                            Text {
                                id: segText
                                anchors.centerIn: parent
                                text: seg.modelData.label
                                color: Files.sort === seg.modelData.id ? page.th.text : page.th.muted
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: Files.setSort(seg.modelData.id)
                            }
                        }
                    }
                }
            }
        }

        // ── lista ────────────────────────────────────────────────────
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ListView {
                id: list
                anchors.fill: parent
                clip: true
                model: Files
                spacing: 0
                boundsBehavior: Flickable.StopAtBounds
                keyNavigationEnabled: true
                highlightMoveDuration: 0
                currentIndex: 0
                bottomMargin: Files.markedCount > 0 ? 70 : 8
                ScrollBar.vertical: ScrollBar {
                    policy: ScrollBar.AsNeeded
                    visible: size < 1.0
                    contentItem: Rectangle { implicitWidth: 6; radius: 3; color: page.th.line2 }
                }
                delegate: FileRow {
                    id: fileRow
                    onActivated: { list.currentIndex = index; list.forceActiveFocus(); }
                    onOpened: Scan.openInExplorer(path)
                    onMenuRequested: (mx, my) => page.openMenu(fileRow, mx, my)
                }
                Keys.onSpacePressed: Files.toggleMark(currentIndex)
                Keys.onReturnPressed: Scan.openInExplorer(Files.pathAt(currentIndex))
                Keys.onDeletePressed: (e) => (e.modifiers & Qt.ShiftModifier) ? page.deleteCurrentOrMarked()
                                                                              : page.trashCurrentOrMarked()
                // tecla Menú o Mayús+F10: menú contextual del archivo actual
                Keys.onPressed: (e) => {
                    if (e.key === Qt.Key_Menu || (e.key === Qt.Key_F10 && (e.modifiers & Qt.ShiftModifier))) {
                        page.openMenuOnCurrent();
                        e.accepted = true;
                    }
                }
                Keys.onEscapePressed: Files.clearMarks()
            }

            // estado vacío
            Column {
                anchors.centerIn: parent
                spacing: 14
                visible: list.count === 0 && !Files.loading
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    color: page.th.text
                    font.pixelSize: 15
                    text: page.info.scanning ? "Buscando archivos…"
                        : !page.scanned ? "Analiza " + (page.driveInfo ? page.driveInfo.label : "la unidad") + " para ver qué ocupa espacio"
                        : "Ningún archivo coincide con el filtro"
                }
                Button2 {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: !page.scanned && !page.info.scanning
                    kind: "primary"
                    text: "Analizar " + (page.driveInfo ? page.driveInfo.label : "")
                    onClicked: page.requestScan()
                }
            }

            // barra flotante de acción
            Rectangle {
                id: action
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Files.markedCount > 0 ? 14 : -60
                Behavior on anchors.bottomMargin { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
                visible: anchors.bottomMargin > -50
                width: actionRow.implicitWidth + 24
                height: 48
                radius: 10
                color: page.th.raised
                border.color: page.th.line2
                RowLayout {
                    id: actionRow
                    anchors.centerIn: parent
                    spacing: 14
                    Text {
                        textFormat: Text.StyledText
                        color: page.th.text
                        text: "<b>" + Files.markedCount + (Files.markedCount === 1 ? " marcado" : " marcados") + "</b>"
                              + "&nbsp;&nbsp;<font color='" + page.th.muted + "'>" + Fmt.size(Files.markedBytes) + "</font>"
                        Layout.leftMargin: 4
                    }
                    Button2 { kind: "flat"; compact: true; text: "Desmarcar"; onClicked: Files.clearMarks() }
                    Button2 {
                        kind: "danger"; compact: true; text: "Mover a la papelera"
                        enabled2: !page.info.scanning
                        onClicked: page.requestTrash(Files.markedPaths(), Files.markedBytes)
                    }
                }
            }
        }
    }
}
