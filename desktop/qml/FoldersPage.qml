import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L

// Carpetas: navegación por niveles con el tamaño de cada subcarpeta.
Item {
    id: page
    signal requestTrash(var paths, real bytes)
    signal showFiles(string path)
    readonly property var th: Theme.t
    readonly property var info: Scan.info
    property string current: ""
    property int rev: 0
    readonly property string root: info.root
    readonly property string here: current !== "" ? current : root
    readonly property var children: { rev; return root ? Scan.folderChildren(here) : []; }
    readonly property var summary: { rev; return root ? Scan.folderInfo(here) : ({}); }
    readonly property real biggest: children.length ? children[0].size : 1

    Connections {
        target: Scan
        function onResultsChanged() { page.rev++; }
    }
    // Otra unidad: se vuelve a su raíz (comparar prefijos no basta: en Linux todo empieza por "/")
    onRootChanged: current = ""

    function enter(path) { current = path; list.currentIndex = 0; list.forceActiveFocus(); }
    function up() {
        if (here === root || here === "") return;
        var parent = here.replace(/[\\\/][^\\\/]+[\\\/]?$/, "");
        if (parent.length <= root.length) parent = root;
        enter(parent === root ? "" : parent);
    }
    // migas de pan: raíz + segmentos por debajo
    readonly property var crumbs: {
        if (!root) return [];
        // "\" en Windows (C:\Users), "/" en Linux (/home/ana)
        var sep = root.indexOf("\\") >= 0 ? "\\" : "/";
        var drive = Scan.drives.find(d => d.root === root);
        var out = [{ label: drive ? drive.label : root.replace(/\\$/, ""), path: "" }];
        if (here === root) return out;
        var rest = here.substring(root.length).replace(/^[\\\/]/, "");
        var acc = root.replace(/\\$/, "");
        rest.split(/[\\\/]/).forEach(function (seg) {
            acc = acc.endsWith(sep) ? acc + seg : acc + sep + seg;
            out.push({ label: seg, path: acc });
        });
        return out;
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 26
        anchors.topMargin: 22
        spacing: 14

        PageHeader {
            Layout.fillWidth: true
            title: "Carpetas"
            subtitle: page.root
                ? "<b>" + Fmt.size(page.summary.size || 0) + "</b> en " + Fmt.count(page.summary.files || 0) + " archivos dentro de esta carpeta"
                : ""
            Button2 {
                visible: page.root !== ""
                compact: true
                icon: L.ICON.file
                text: "Ver sus archivos"
                onClicked: page.showFiles(page.here)
            }
            Button2 {
                visible: page.root !== ""
                compact: true
                icon: L.ICON.open
                text: "Abrir en el " + Plat.t.fileManager
                onClicked: Scan.openInExplorer(page.here)
            }
        }

        // migas de pan
        Flow {
            Layout.fillWidth: true
            visible: page.crumbs.length > 0
            spacing: 4
            Repeater {
                model: page.crumbs
                delegate: Row {
                    required property var modelData
                    required property int index
                    spacing: 4
                    Icon {
                        visible: index > 0
                        d: L.ICON.chevRight; size: 12; color: page.th.dim
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Rectangle {
                        width: crumbText.implicitWidth + 14
                        height: 26
                        radius: 6
                        color: crumbMouse.containsMouse ? page.th.raised : "transparent"
                        Text {
                            id: crumbText
                            anchors.centerIn: parent
                            text: modelData.label
                            color: index === page.crumbs.length - 1 ? page.th.text : page.th.muted
                            font.weight: index === page.crumbs.length - 1 ? Font.DemiBold : Font.Normal
                        }
                        MouseArea {
                            id: crumbMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: page.enter(modelData.path)
                        }
                    }
                }
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ListView {
                id: list
                anchors.fill: parent
                clip: true
                model: page.children
                keyNavigationEnabled: true
                highlightMoveDuration: 0
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { visible: size < 1.0; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: page.th.line2 } }
                Keys.onReturnPressed: if (currentItem && currentItem.item.hasChildren) page.enter(currentItem.item.path)
                Keys.onBackPressed: page.up()
                Keys.onPressed: (e) => { if (e.key === Qt.Key_Backspace || e.key === Qt.Key_Left) { page.up(); e.accepted = true; } }
                Keys.onDeletePressed: if (currentItem) page.requestTrash([currentItem.item.path], currentItem.item.size)

                delegate: Rectangle {
                    id: row
                    required property var modelData
                    required property int index
                    readonly property var item: modelData
                    readonly property bool current: ListView.isCurrentItem && list.activeFocus
                    width: list.width
                    height: 54
                    radius: 7
                    color: current ? page.th.cur : rowMouse.containsMouse ? page.th.surface : "transparent"
                    border.width: current ? 1 : 0
                    border.color: page.th.curRing

                    MouseArea {
                        id: rowMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: { list.currentIndex = row.index; list.forceActiveFocus(); }
                        onDoubleClicked: if (row.item.hasChildren) page.enter(row.item.path)
                    }

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 12
                        anchors.rightMargin: 12
                        spacing: 14
                        Icon { d: L.ICON.folder; color: page.th.muted }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            RowLayout {
                                spacing: 10
                                Text { text: row.item.name; color: page.th.text; elide: Text.ElideMiddle; Layout.maximumWidth: row.width * 0.5 }
                                Text {
                                    text: Fmt.count(row.item.files) + " archivos"
                                    color: page.th.dim
                                    font.pixelSize: 12
                                }
                            }
                            SizeBar {
                                Layout.fillWidth: true
                                Layout.maximumWidth: 640
                                implicitHeight: 3
                                frac: row.item.size / page.biggest
                                fill: page.th.accentText
                            }
                        }
                        // acciones al pasar el ratón
                        Row {
                            spacing: 4
                            opacity: rowMouse.containsMouse || row.current ? 1 : 0
                            Repeater {
                                model: [
                                    { icon: L.ICON.file, tip: "Ver sus archivos", act: "files" },
                                    { icon: L.ICON.open, tip: "Abrir en el " + Plat.t.fileManager, act: "open" },
                                    { icon: L.ICON.trash, tip: "Mover a la papelera", act: "trash" }
                                ]
                                delegate: Rectangle {
                                    required property var modelData
                                    width: 28; height: 28; radius: 6
                                    color: actMouse.containsMouse ? page.th.raised : "transparent"
                                    Icon { anchors.centerIn: parent; d: modelData.icon; size: 14; color: modelData.act === "trash" && actMouse.containsMouse ? page.th.danger : page.th.muted }
                                    MouseArea {
                                        id: actMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        ToolTip.visible: containsMouse
                                        ToolTip.delay: 400
                                        ToolTip.text: modelData.tip
                                        onClicked: {
                                            if (modelData.act === "files") page.showFiles(row.item.path);
                                            else if (modelData.act === "open") Scan.openInExplorer(row.item.path);
                                            else page.requestTrash([row.item.path], row.item.size);
                                        }
                                    }
                                }
                            }
                        }
                        Text {
                            Layout.preferredWidth: 54
                            horizontalAlignment: Text.AlignRight
                            text: page.summary.size > 0 ? Math.round(row.item.size / page.summary.size * 100) + " %" : ""
                            color: page.th.muted
                            font.pixelSize: 12
                        }
                        Text {
                            Layout.preferredWidth: 90
                            horizontalAlignment: Text.AlignRight
                            text: Fmt.size(row.item.size)
                            color: page.th.text
                            font.pixelSize: 14
                            font.weight: Font.DemiBold
                        }
                        Icon {
                            d: L.ICON.chevRight; size: 14
                            color: row.item.hasChildren ? page.th.muted : "transparent"
                        }
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: list.count === 0
                color: page.th.muted
                horizontalAlignment: Text.AlignHCenter
                text: !page.root ? "Analiza una unidad para ver sus carpetas"
                    : page.info.scanning ? "Las carpetas aparecen al terminar el análisis"
                    : "Esta carpeta no tiene subcarpetas"
            }
        }
    }
}
