import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window
import "labels.js" as L

ApplicationWindow {
    id: win
    width: Math.min(1440, Screen.desktopAvailableWidth - 40)
    height: Math.min(900, Screen.desktopAvailableHeight - 40)
    x: (Screen.desktopAvailableWidth - width) / 2
    y: (Screen.desktopAvailableHeight - height) / 2
    minimumWidth: 1040
    minimumHeight: 640
    visible: true
    title: "Disk Analyzer"
    flags: Qt.Window | Qt.FramelessWindowHint
    color: th.bg
    font.family: "Segoe UI Variable Text"
    font.pixelSize: 13

    readonly property var th: Theme.t
    readonly property bool maximized: visibility === Window.Maximized
    property int page: 0
    property bool railCollapsed: Prefs.get("railCollapsed") === true || Prefs.get("railCollapsed") === "true"
    property bool sideCollapsed: Prefs.get("sideCollapsed") === true || Prefs.get("sideCollapsed") === "true"

    function toggleRail() { railCollapsed = !railCollapsed; Prefs.set("railCollapsed", railCollapsed); }
    function toggleSide() { sideCollapsed = !sideCollapsed; Prefs.set("sideCollapsed", sideCollapsed); }
    property string drive: Prefs.get("drive") || "C:\\"
    readonly property var driveInfo: Scan.drives.find(d => d.root === drive) || Scan.drives[0] || null

    // solo desarrollo: DKA_SCREENSHOT (ver desktop/app.py)
    property string shotPath: ""
    onShotPathChanged: if (shotPath) shotRoot.grabToImage(r => { r.saveToFile(shotPath); Qt.quit(); })

    function toggleMaximized() { maximized ? showNormal() : showMaximized(); }

    function navigate(i) {
        page = i;
        if (i === 0) Qt.callLater(filesPage.focusList);
    }

    function scanDrive(root) {
        drive = root;
        Prefs.set("drive", root);
        Files.setCategory("");
        Files.setOldOnly(false);
        Files.clearMarks();
        Scan.startScan(root);
        navigate(0);
    }

    function scanButton() {
        if (Scan.info.scanning) Scan.cancelScan();
        else if (driveInfo) scanDrive(driveInfo.root);
    }

    function confirmTrash(paths, bytes) {
        if (!paths || paths.length === 0) return;
        if (Scan.info.scanning) {
            toasts.show("Espera a que termine el análisis para borrar archivos", "error");
            return;
        }
        confirm.paths = paths;
        confirm.bytes = bytes;
        confirm.open();
    }

    Component.onCompleted: {
        if (driveInfo) drive = driveInfo.root;
        Qt.callLater(filesPage.focusList);
    }

    // borde de la ventana sin marco
    Rectangle {
        anchors.fill: parent
        color: "transparent"
        border.width: win.maximized ? 0 : 1
        border.color: win.th.line2
        z: 100
    }

    Rectangle {
    id: shotRoot
    anchors.fill: parent
    color: win.th.bg
    ColumnLayout {
        id: rootLayout
        anchors.fill: parent
        spacing: 0

        TitleBar {
            Layout.fillWidth: true
            window: win
            drive: win.driveInfo ? win.driveInfo.root : ""
            onDriveClicked: (root) => {
                if (Scan.info.scanning && Scan.info.root === root) return;
                win.scanDrive(root);
            }
            onScanClicked: win.scanButton()
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            NavRail {
                Layout.preferredWidth: win.railCollapsed ? 56 : 196
                Behavior on Layout.preferredWidth { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
                Layout.fillHeight: true
                clip: true
                page: win.page
                collapsed: win.railCollapsed
                onNavigate: (i) => win.navigate(i)
                onToggleCollapsed: win.toggleRail()
            }

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: win.page

                FilesPage {
                    id: filesPage
                    driveInfo: win.driveInfo
                    onRequestTrash: (paths, bytes) => win.confirmTrash(paths, bytes)
                    onRequestScan: win.scanButton()
                }
                PlaceholderPage {
                    title: "Carpetas"
                    icon: L.ICON.folder
                    description: "El árbol de carpetas con su tamaño llega en la siguiente fase del rediseño. Mientras tanto, filtra la lista de Archivos por ruta con la tecla /."
                }
                PlaceholderPage {
                    title: "Duplicados"
                    icon: L.ICON.dup
                    description: Scan.info.dupGroups > 0
                        ? Fmt.count(Scan.info.dupGroups) + " grupos de posibles duplicados ocupan " + Fmt.size(Scan.info.dupBytes) + " de más. La revisión de duplicados llega en la siguiente fase del rediseño."
                        : "La revisión de duplicados llega en la siguiente fase del rediseño."
                }
                PlaceholderPage {
                    title: "Limpieza"
                    icon: L.ICON.trash
                    description: "La limpieza guiada de temporales, cachés y dependencias llega en la siguiente fase del rediseño. Ya puedes marcar archivos en Archivos y moverlos a la papelera."
                }
                PlaceholderPage {
                    title: "Riesgos"
                    icon: L.ICON.warn
                    description: "La detección de ejecutables sospechosos y archivos anómalos llega en la siguiente fase del rediseño."
                }
                SettingsPage {}
            }

            SidePanel {
                Layout.preferredWidth: 300
                Layout.fillHeight: true
                visible: win.page === 0 && !win.sideCollapsed
                onCollapse: win.toggleSide()
                onOpenCleanup: win.navigate(3)
                onShowOld: { Files.setCategory(""); Files.setOldOnly(true); win.navigate(0); }
                onAskAssistant: toasts.show("El chat con el asistente llega en la siguiente fase del rediseño", "info")
            }

            // panel derecho plegado: franja con accesos para volver a abrirlo
            Rectangle {
                Layout.preferredWidth: 44
                Layout.fillHeight: true
                visible: win.page === 0 && win.sideCollapsed
                color: win.th.side
                Rectangle { width: 1; height: parent.height; color: win.th.line }
                Column {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 18
                    spacing: 6
                    Repeater {
                        model: [
                            { icon: L.ICON.panelLeft, tip: "Mostrar panel (Ctrl+J)", badge: "" },
                            { icon: L.ICON.trash, tip: "Espacio recuperable", badge: Scan.info.hasResult ? "dot" : "" },
                            { icon: L.ICON.spark, tip: "Asistente", badge: "" }
                        ]
                        delegate: Rectangle {
                            id: stripBtn
                            required property var modelData
                            width: 30; height: 30; radius: 7
                            color: stripMouse.containsMouse ? win.th.raised : "transparent"
                            Icon { anchors.centerIn: parent; d: stripBtn.modelData.icon; size: 15; color: win.th.muted }
                            Rectangle {
                                visible: stripBtn.modelData.badge !== ""
                                x: 20; y: 5; width: 6; height: 6; radius: 3
                                color: win.th.warn
                            }
                            MouseArea {
                                id: stripMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: win.toggleSide()
                                ToolTip.visible: containsMouse
                                ToolTip.delay: 400
                                ToolTip.text: stripBtn.modelData.tip
                            }
                        }
                    }
                }
            }
        }

        StatusBar {
            Layout.fillWidth: true
            unit: win.page === 0 ? filesPage.unit : 0
        }
    }

    }

    // ── redimensionado de la ventana sin marco ─────────────────────────
    component Edge: MouseArea {
        property int edges
        enabled: !win.maximized
        z: 101
        onPressed: win.startSystemResize(edges)
    }
    Edge { edges: Qt.LeftEdge; cursorShape: Qt.SizeHorCursor; width: 5; anchors { left: parent.left; top: parent.top; bottom: parent.bottom; topMargin: 8; bottomMargin: 8 } }
    Edge { edges: Qt.RightEdge; cursorShape: Qt.SizeHorCursor; width: 5; anchors { right: parent.right; top: parent.top; bottom: parent.bottom; topMargin: 8; bottomMargin: 8 } }
    Edge { edges: Qt.BottomEdge; cursorShape: Qt.SizeVerCursor; height: 5; anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 8; rightMargin: 8 } }
    Edge { edges: Qt.TopEdge; cursorShape: Qt.SizeVerCursor; height: 4; anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 8; rightMargin: 150 } }
    Edge { edges: Qt.LeftEdge | Qt.TopEdge; cursorShape: Qt.SizeFDiagCursor; width: 8; height: 8; anchors { left: parent.left; top: parent.top } }
    Edge { edges: Qt.RightEdge | Qt.BottomEdge; cursorShape: Qt.SizeFDiagCursor; width: 10; height: 10; anchors { right: parent.right; bottom: parent.bottom } }
    Edge { edges: Qt.LeftEdge | Qt.BottomEdge; cursorShape: Qt.SizeBDiagCursor; width: 8; height: 8; anchors { left: parent.left; bottom: parent.bottom } }

    // ── atajos ──────────────────────────────────────────────────────────
    Shortcut { sequences: ["1"]; onActivated: win.navigate(0) }
    Shortcut { sequences: ["2"]; onActivated: win.navigate(1) }
    Shortcut { sequences: ["3"]; onActivated: win.navigate(2) }
    Shortcut { sequences: ["4"]; onActivated: win.navigate(3) }
    Shortcut { sequences: ["5"]; onActivated: win.navigate(4) }
    Shortcut { sequences: ["Ctrl+,"]; onActivated: win.navigate(5) }
    Shortcut { sequences: ["Ctrl+B"]; onActivated: win.toggleRail() }
    Shortcut { sequences: ["Ctrl+J"]; onActivated: win.toggleSide() }
    Shortcut { sequences: ["F5"]; onActivated: if (!Scan.info.scanning && win.driveInfo) win.scanDrive(win.driveInfo.root) }
    Shortcut { sequences: ["F1"]; onActivated: help.open() }
    Shortcut { sequences: ["Ctrl+K"]; onActivated: toasts.show("El chat con el asistente llega en la siguiente fase del rediseño", "info") }
    Shortcut {
        sequences: ["/"]
        onActivated: { win.navigate(0); filesPage.search.forceActiveFocus(); filesPage.search.selectAll(); }
    }
    Shortcut {
        sequences: ["Esc"]
        enabled: win.page === 0 && !filesPage.search.activeFocus
        onActivated: { Files.clearMarks(); Files.setCategory(""); Files.setOldOnly(false); }
    }

    Connections {
        target: Scan
        function onToast(msg, kind) { toasts.show(msg, kind); }
    }

    // ── confirmación de borrado ─────────────────────────────────────────
    Popup {
        id: confirm
        property var paths: []
        property real bytes: 0
        anchors.centerIn: Overlay.overlay
        width: 440
        modal: true
        focus: true
        padding: 22
        closePolicy: Popup.CloseOnEscape
        Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, win.th.light ? 0.25 : 0.55) }
        background: Rectangle { radius: 12; color: win.th.raised; border.color: win.th.line2 }
        onClosed: filesPage.focusList()

        contentItem: ColumnLayout {
            spacing: 10
            Keys.onReturnPressed: { Scan.trashPaths(confirm.paths); confirm.close(); }
            Text {
                text: confirm.paths.length === 1 ? "¿Mover a la papelera?" : "¿Mover " + confirm.paths.length + " elementos a la papelera?"
                color: win.th.text
                font.pixelSize: 17
                font.weight: Font.DemiBold
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                lineHeight: 1.3
                color: win.th.muted
                text: (confirm.paths.length === 1 ? Fmt.shortPath(confirm.paths[0] || "") + "\n\n" : "")
                      + "Liberarás " + Fmt.size(confirm.bytes) + ". Puedes recuperarlos desde la Papelera de reciclaje."
            }
            RowLayout {
                Layout.topMargin: 10
                Layout.alignment: Qt.AlignRight
                spacing: 10
                Button2 { text: "Cancelar"; onClicked: confirm.close() }
                Button2 {
                    kind: "danger"
                    text: "Mover a la papelera"
                    onClicked: { Scan.trashPaths(confirm.paths); confirm.close(); }
                }
            }
        }
    }

    // ── ayuda de atajos ─────────────────────────────────────────────────
    Popup {
        id: help
        anchors.centerIn: Overlay.overlay
        modal: true
        padding: 24
        Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, win.th.light ? 0.25 : 0.55) }
        background: Rectangle { radius: 12; color: win.th.raised; border.color: win.th.line2 }
        contentItem: ColumnLayout {
            spacing: 14
            Text { text: "Atajos de teclado"; color: win.th.text; font.pixelSize: 17; font.weight: Font.DemiBold }
            ShortcutList {}
        }
    }

    // ── avisos ──────────────────────────────────────────────────────────
    Column {
        id: toasts
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 46
        spacing: 8
        z: 50

        function show(msg, kind) { toastModel.append({ msg: msg, kind: kind || "info" }); }

        ListModel { id: toastModel }
        Repeater {
            model: toastModel
            delegate: Rectangle {
                id: toast
                required property int index
                required property string msg
                required property string kind
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(560, toastText.implicitWidth + 44)
                height: 40
                radius: 9
                color: win.th.raised
                border.color: kind === "error" ? win.th.danger : win.th.line2
                opacity: 0
                Component.onCompleted: opacity = 1
                Behavior on opacity { NumberAnimation { duration: 160 } }
                Rectangle {
                    x: 12; anchors.verticalCenter: parent.verticalCenter
                    width: 8; height: 8; radius: 4
                    color: toast.kind === "error" ? win.th.danger : toast.kind === "ok" ? win.th.cats["Desarrollo (compilados)"] : win.th.accentText
                }
                Text {
                    id: toastText
                    x: 28
                    width: parent.width - 40
                    anchors.verticalCenter: parent.verticalCenter
                    text: toast.msg
                    color: win.th.text
                    elide: Text.ElideRight
                }
                Timer { running: true; interval: toast.kind === "error" ? 6000 : 3500; onTriggered: toastModel.remove(toast.index) }
            }
        }
    }
}
