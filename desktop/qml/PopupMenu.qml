import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Menú contextual con el estilo de la app.
// items: [{ id, label, icon, hint, danger, enabled }] o { sep: true }
Popup {
    id: menu
    property string header: ""
    property string subheader: ""
    property var items: []
    property int current: -1
    signal triggered(string id)
    readonly property var th: Theme.t

    function popupAt(px, py) {
        x = px;
        y = py;
        current = -1;
        open();
    }
    function usable(i) { return i >= 0 && i < items.length && !items[i].sep && items[i].enabled !== false; }
    function step(dir) {
        var i = current;
        for (var n = 0; n < items.length; n++) {
            i = (i + dir + items.length) % items.length;
            if (usable(i)) { current = i; return; }
        }
    }
    function fire(i) {
        if (!usable(i)) return;
        var id = items[i].id;
        close();
        triggered(id);
    }

    width: 290
    padding: 5
    margins: 8
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle {
        radius: 10
        color: menu.th.raised
        border.color: menu.th.line2
    }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 90 } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 70 } }

    contentItem: FocusScope {
        implicitHeight: col.implicitHeight
        focus: true
        Keys.onUpPressed: menu.step(-1)
        Keys.onDownPressed: menu.step(1)
        Keys.onReturnPressed: menu.fire(menu.current)
        Keys.onEnterPressed: menu.fire(menu.current)

        Column {
            id: col
            width: parent.width
            spacing: 1

            // cabecera: a qué afecta el menú
            Column {
                visible: menu.header !== ""
                width: parent.width
                topPadding: 6
                bottomPadding: 7
                leftPadding: 10
                rightPadding: 10
                spacing: 1
                Text {
                    width: parent.width - 20
                    text: menu.header
                    color: menu.th.text
                    font.pixelSize: 12
                    font.weight: Font.DemiBold
                    elide: Text.ElideMiddle
                }
                Text {
                    visible: text !== ""
                    width: parent.width - 20
                    text: menu.subheader
                    color: menu.th.dim
                    font.pixelSize: 11
                    elide: Text.ElideMiddle
                }
            }
            Rectangle { visible: menu.header !== ""; width: parent.width; height: 1; color: menu.th.line }

            Repeater {
                model: menu.items
                delegate: Item {
                    id: entry
                    required property var modelData
                    required property int index
                    readonly property bool sep: modelData.sep === true
                    readonly property bool on: modelData.enabled !== false
                    readonly property color fg: !on ? menu.th.dim : modelData.danger ? menu.th.danger : menu.th.text
                    width: col.width
                    height: sep ? 9 : 34

                    Rectangle {
                        visible: entry.sep
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width
                        height: 1
                        color: menu.th.line
                    }
                    Rectangle {
                        visible: !entry.sep
                        anchors.fill: parent
                        radius: 7
                        color: menu.current === entry.index && entry.on
                               ? (entry.modelData.danger ? Qt.rgba(menu.th.danger.r, menu.th.danger.g, menu.th.danger.b, 0.14) : menu.th.surface)
                               : "transparent"
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            spacing: 10
                            Icon { d: entry.modelData.icon || ""; size: 14; color: entry.fg; visible: !!entry.modelData.icon }
                            Text {
                                Layout.fillWidth: true
                                text: entry.modelData.label || ""
                                color: entry.fg
                                font.pixelSize: 13
                                elide: Text.ElideRight
                            }
                            Text {
                                visible: !!entry.modelData.hint
                                text: entry.modelData.hint || ""
                                color: menu.th.dim
                                font.pixelSize: 11
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: entry.on ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onEntered: menu.current = entry.on ? entry.index : -1
                            onClicked: menu.fire(entry.index)
                        }
                    }
                }
            }
        }
    }
}
