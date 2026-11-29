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

    // Secciones (índice de página)
    readonly property int pFiles: 0
    readonly property int pFolders: 1
    readonly property int pDups: 2
    readonly property int pCleanup: 3
    readonly property int pRisks: 4
    readonly property int pSystem: 5
    readonly property int pSettings: 6

    readonly property var th: Theme.t
    readonly property bool maximized: visibility === Window.Maximized
    property int page: 0
    property bool railCollapsed: Prefs.get("railCollapsed") === true || Prefs.get("railCollapsed") === "true"
    property bool sideCollapsed: Prefs.get("sideCollapsed") === true || Prefs.get("sideCollapsed") === "true"
    property string drive: Prefs.get("drive") || "C:\\"
    readonly property var driveInfo: Scan.drives.find(d => d.root === drive) || Scan.drives[0] || null

    // solo desarrollo: DKA_SCREENSHOT (ver desktop/app.py)
    property string shotPath: ""
    signal shotSaved()
    onShotPathChanged: if (shotPath) shotRoot.grabToImage(r => { r.saveToFile(shotPath); shotPath = ""; shotSaved(); })

    onPageChanged: System.setActive(page === pSystem)

    function toggleRail() { railCollapsed = !railCollapsed; Prefs.set("railCollapsed", railCollapsed); }
    function toggleSide() { sideCollapsed = !sideCollapsed; Prefs.set("sideCollapsed", sideCollapsed); }
    function toggleMaximized() { maximized ? showNormal() : showMaximized(); }

    function navigate(i) {
        page = i;
        if (i === pFiles) Qt.callLater(filesPage.focusList);
    }

    // Muestra la unidad con el análisis de esta sesión si ya lo tiene (rescan: analiza de nuevo)
    function scanDrive(root, rescan) {
        drive = root;
        Prefs.set("drive", root);
        Files.setCategory("");
        Files.setOldOnly(false);
        Files.setParentPath("");
        Files.clearMarks();
        if (rescan) Scan.startScan(root);
        else if (Scan.openDrive(root)) return;   // análisis recuperado: se sigue en la misma sección
        navigate(pFiles);
    }

    function scanButton() {
        if (Scan.info.scanning) Scan.cancelScan();
        else if (driveInfo) scanDrive(driveInfo.root, true);
    }

    function showFilesIn(path) {
        Files.setCategory("");
        Files.setOldOnly(false);
        Files.setParentPath(path);
        navigate(pFiles);
    }

    function openChat() { chat.show(); }

    // Confirmación genérica: título, texto, botón y acción
    function ask(title, body, action, onAccept) {
        confirm.title = title;
        confirm.body = body;
        confirm.action = action;
        confirm.accept = onAccept;
        confirm.enterConfirms = true;
        confirm.open();
    }

    function confirmDelete(paths, bytes) {
        if (!paths || paths.length === 0) return;
        if (Scan.info.scanning) {
            toasts.show("Espera a que termine el análisis para borrar archivos", "error");
            return;
        }
        ask(paths.length === 1 ? "¿Eliminar para siempre?" : "¿Eliminar " + paths.length + " elementos para siempre?",
            (paths.length === 1 ? Fmt.shortPath(paths[0]) + "

" : "")
                + "Liberarás " + Fmt.size(bytes) + ". No irá a la papelera: no se podrá recuperar.",
            "Eliminar para siempre",
            () => Scan.deletePaths(paths));
        confirm.enterConfirms = false;   // borrado irreversible: solo con clic
    }

    function confirmTrash(paths, bytes) {
        if (!paths || paths.length === 0) return;
        if (Scan.info.scanning) {
            toasts.show("Espera a que termine el análisis para borrar archivos", "error");
            return;
        }
        ask(paths.length === 1 ? "¿Mover a la papelera?" : "¿Mover " + paths.length + " elementos a la papelera?",
            (paths.length === 1 ? Fmt.shortPath(paths[0]) + "\n\n" : "")
                + "Liberarás " + Fmt.size(bytes) + ". Puedes recuperarlos desde la " + Plat.t.trash + ".",
            "Mover a la papelera",
            () => Scan.trashPaths(paths));
    }

    function confirmCleanTemp(roots, bytes) {
        if (!roots || roots.length === 0) return;
        ask("¿Vaciar " + (roots.length === 1 ? "esta carpeta temporal" : roots.length + " carpetas temporales") + "?",
            "Se borrarán de forma permanente unos " + Fmt.size(bytes) + " de archivos temporales. "
                + "No van a la papelera. Los archivos que estén en uso se dejan donde están.",
            "Vaciar",
            () => Scan.cleanTemp(roots));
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
            anchors.fill: parent
            spacing: 0

            TitleBar {
                Layout.fillWidth: true
                window: win
                drive: win.driveInfo ? win.driveInfo.root : ""
                driveLabel: win.driveInfo ? win.driveInfo.label : ""
                onDriveClicked: (root) => {
                    if (Scan.info.root === root && (Scan.info.scanning || Scan.info.hasResult)) return;
                    win.scanDrive(root, false);
                }
                onScanClicked: win.scanButton()
            }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true

                RowLayout {
                    anchors.fill: parent
                    spacing: 0

                    NavRail {
                        Layout.preferredWidth: win.railCollapsed ? 60 : 196
                        Behavior on Layout.preferredWidth { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
                        Layout.fillHeight: true
                        page: win.page
                        collapsed: win.railCollapsed
                        onNavigate: (i) => win.navigate(i)
                        onToggleCollapsed: win.toggleRail()
                    }

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        ThemeBackdrop {
                            anchors.fill: parent
                            tones: win.th.backdrop ?? null
                        }

                        StackLayout {
                            anchors.fill: parent
                            currentIndex: win.page

                            FilesPage {
                                id: filesPage
                                objectName: "filesPage"
                                driveInfo: win.driveInfo
                                onRequestTrash: (paths, bytes) => win.confirmTrash(paths, bytes)
                                onRequestDelete: (paths, bytes) => win.confirmDelete(paths, bytes)
                                onAskAi: (item) => { win.openChat(); Chat.askAboutFile(item); }
                                onNotify: (message) => toasts.show(message, "ok")
                                onRequestScan: win.scanButton()
                            }
                            FoldersPage {
                                onRequestTrash: (paths, bytes) => win.confirmTrash(paths, bytes)
                                onShowFiles: (path) => win.showFilesIn(path)
                            }
                            DuplicatesPage {
                                onRequestTrash: (paths, bytes) => win.confirmTrash(paths, bytes)
                                onAskAi: (group) => { win.openChat(); Chat.askAboutDuplicates(group); }
                            }
                            CleanupPage {
                                onRequestTrash: (paths, bytes) => win.confirmTrash(paths, bytes)
                                onRequestCleanTemp: (roots, bytes) => win.confirmCleanTemp(roots, bytes)
                                onOpenDuplicates: win.navigate(win.pDups)
                            }
                            RisksPage {
                                onAskAssistant: (risk) => { win.openChat(); Chat.askAboutRisk(risk); }
                            }
                            SystemPage {}
                            SettingsPage { id: settingsPage }
                        }
                    }

                    SidePanel {
                        Layout.preferredWidth: 300
                        Layout.fillHeight: true
                        visible: win.page === win.pFiles && !win.sideCollapsed
                        onCollapse: win.toggleSide()
                        onOpenCleanup: win.navigate(win.pCleanup)
                        onShowOld: { Files.setCategory(""); Files.setParentPath(""); Files.setOldOnly(true); win.navigate(win.pFiles); }
                        onAskAssistant: win.openChat()
                    }

                    // panel derecho plegado: franja con accesos para volver a abrirlo
                    Rectangle {
                        Layout.preferredWidth: 48
                        Layout.fillHeight: true
                        visible: win.page === win.pFiles && win.sideCollapsed
                        color: win.th.side
                        Rectangle { width: 1; height: parent.height; color: win.th.line }
                        Column {
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: 14
                            spacing: 6
                            Repeater {
                                model: [
                                    { icon: L.ICON.panelLeft, tip: "Mostrar panel", key: "Ctrl J", act: "side", badge: false },
                                    { icon: L.ICON.trash, tip: "Limpieza", key: "4", act: "cleanup", badge: Scan.info.hasResult },
                                    { icon: L.ICON.spark, tip: "Asistente", key: "Ctrl K", act: "chat", badge: false }
                                ]
                                delegate: Rectangle {
                                    id: stripBtn
                                    required property var modelData
                                    width: 34; height: 34; radius: 9
                                    color: stripMouse.containsMouse ? win.th.raised : "transparent"
                                    Icon { anchors.centerIn: parent; d: stripBtn.modelData.icon; size: 16; color: stripMouse.containsMouse ? win.th.text : win.th.muted }
                                    Rectangle {
                                        visible: stripBtn.modelData.badge
                                        x: 22; y: 6; width: 7; height: 7; radius: 3.5
                                        color: win.th.warn
                                    }
                                    MouseArea {
                                        id: stripMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: stripBtn.modelData.act === "side" ? win.toggleSide()
                                                 : stripBtn.modelData.act === "chat" ? win.openChat() : win.navigate(win.pCleanup)
                                    }
                                    ToolTip {
                                        visible: stripMouse.containsMouse
                                        delay: 250
                                        x: -width - 8
                                        y: (parent.height - height) / 2
                                        padding: 0
                                        background: Rectangle { radius: 7; color: win.th.raised; border.color: win.th.line2 }
                                        contentItem: Row {
                                            padding: 8; leftPadding: 10; spacing: 8
                                            Text { text: stripBtn.modelData.tip; color: win.th.text; anchors.verticalCenter: parent.verticalCenter }
                                            KeyCap { text: stripBtn.modelData.key; anchors.verticalCenter: parent.verticalCenter }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // fondo que cierra el chat al pulsar fuera
                MouseArea {
                    anchors.fill: parent
                    visible: chat.open
                    onClicked: chat.hide()
                }

                ChatPanel {
                    id: chat
                    objectName: "chatPanel"
                    height: parent.height
                    z: 20
                    onOpenSettings: { hide(); win.navigate(win.pSettings); settingsPage.showAi(); }
                }
            }

            StatusBar {
                Layout.fillWidth: true
                unit: win.page === win.pFiles ? filesPage.unit : 0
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
    Shortcut { sequences: ["1"]; onActivated: win.navigate(win.pFiles) }
    Shortcut { sequences: ["2"]; onActivated: win.navigate(win.pFolders) }
    Shortcut { sequences: ["3"]; onActivated: win.navigate(win.pDups) }
    Shortcut { sequences: ["4"]; onActivated: win.navigate(win.pCleanup) }
    Shortcut { sequences: ["5"]; onActivated: win.navigate(win.pRisks) }
    Shortcut { sequences: ["6"]; onActivated: win.navigate(win.pSystem) }
    Shortcut { sequences: ["Ctrl+,"]; onActivated: win.navigate(win.pSettings) }
    Shortcut { sequences: ["Ctrl+B"]; onActivated: win.toggleRail() }
    Shortcut { sequences: ["Ctrl+J"]; onActivated: win.toggleSide() }
    Shortcut { sequences: ["Ctrl+K"]; onActivated: chat.open ? chat.hide() : win.openChat() }
    Shortcut { sequences: ["F5"]; onActivated: if (!Scan.info.scanning && win.driveInfo) win.scanDrive(win.driveInfo.root, true) }
    Shortcut { sequences: ["F1"]; onActivated: help.open() }
    Shortcut {
        sequences: ["/"]
        onActivated: { win.navigate(win.pFiles); filesPage.search.forceActiveFocus(); filesPage.search.selectAll(); }
    }
    Shortcut {
        sequences: ["Esc"]
        enabled: win.page === win.pFiles && !filesPage.search.activeFocus && !chat.open
        onActivated: { Files.clearMarks(); Files.setCategory(""); Files.setOldOnly(false); Files.setParentPath(""); }
    }

    Connections {
        target: Scan
        function onToast(msg, kind) { toasts.show(msg, kind); }
    }
    Connections {
        target: Chat
        function onToast(msg, kind) { toasts.show(msg, kind); }
    }

    // ── confirmación ────────────────────────────────────────────────────
    Popup {
        id: confirm
        objectName: "confirm"
        property string title
        property string body
        property string action
        property var accept: null
        property bool enterConfirms: true
        function go() { const fn = accept; close(); if (fn) fn(); }
        anchors.centerIn: Overlay.overlay
        width: 460
        modal: true
        focus: true
        padding: 22
        closePolicy: Popup.CloseOnEscape
        Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, win.th.light ? 0.25 : 0.55) }
        background: Rectangle { radius: 12; color: win.th.raised; border.color: win.th.line2 }
        onClosed: if (win.page === win.pFiles) filesPage.focusList()

        contentItem: ColumnLayout {
            spacing: 10
            Keys.onReturnPressed: if (confirm.enterConfirms) confirm.go()
            Text {
                text: confirm.title
                color: win.th.text
                font.pixelSize: 17
                font.weight: Font.DemiBold
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                lineHeight: 1.3
                color: win.th.muted
                text: confirm.body
            }
            RowLayout {
                Layout.topMargin: 10
                Layout.alignment: Qt.AlignRight
                spacing: 10
                Button2 { text: "Cancelar"; onClicked: confirm.close() }
                Button2 { kind: "danger"; text: confirm.action; onClicked: confirm.go() }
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
