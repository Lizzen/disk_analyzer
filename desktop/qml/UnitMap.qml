import QtQuick
import "labels.js" as L

// Mapa de la unidad: cada punto vale `unit` bytes. Las categorías llenan
// columnas de arriba abajo; lo ocupado sin analizar va relleno tenue y el
// espacio libre como anillos vacíos.
Item {
    id: map
    property var categories: []
    property real total: 0
    property real used: 0
    property string highlight: ""
    property point hoverPos: Qt.point(0, 0)
    signal hovered(string key)
    signal picked(string key)

    readonly property var th: Theme.t
    readonly property int maxRows: 10
    readonly property int dot: 10
    readonly property int gap: 3
    readonly property int step: dot + gap
    readonly property int maxCols: Math.max(8, Math.floor((width + gap) / step))
    readonly property real unit: total > 0 ? L.niceUnit(total / (maxRows * maxCols)) : L.GB
    readonly property int nDots: total > 0 ? Math.min(maxRows * maxCols, Math.ceil(total / unit)) : 8 * maxCols
    // filas justas para llenar el ancho disponible (entre 6 y 10)
    readonly property int rows: Math.max(6, Math.ceil(nDots / maxCols))
    readonly property var keys: buildKeys()

    implicitHeight: rows * step - gap

    function buildKeys() {
        var out = [];
        for (var i = 0; i < categories.length && out.length < nDots; i++) {
            var n = Math.round(categories[i].bytes / unit);
            for (var j = 0; j < n && out.length < nDots; j++) out.push(categories[i].key);
        }
        var usedDots = Math.min(nDots, Math.round(used / unit));
        while (out.length < usedDots) out.push("_pending");
        while (out.length < nDots) out.push("_free");
        return out;
    }

    function keyAt(x, y) {
        var col = Math.floor(x / step), row = Math.floor(y / step);
        if (row < 0 || row >= rows || col < 0) return "";
        var i = col * rows + row;
        return i < keys.length ? keys[i] : "";
    }

    Repeater {
        model: map.nDots
        delegate: Rectangle {
            required property int index
            readonly property string k: map.keys[index] || "_free"
            // lo ocupado sin analizar es un punto pequeño: no se confunde con "Otros"
            readonly property real sz: k === "_pending" ? map.dot * 0.46 : map.dot
            x: Math.floor(index / map.rows) * map.step + (map.dot - sz) / 2
            y: (index % map.rows) * map.step + (map.dot - sz) / 2
            width: sz
            height: sz
            radius: sz / 2
            color: k === "_free" ? "transparent" : k === "_pending" ? map.th.muted : map.th.cats[k]
            border.width: k === "_free" ? 1.5 : 0
            border.color: map.th.free
            opacity: map.highlight === "" || map.highlight === k ? 1 : 0.22
            Behavior on opacity { NumberAnimation { duration: 140 } }
            Behavior on color { ColorAnimation { duration: 300 } }
        }
    }

    MouseArea {
        width: Math.ceil(map.nDots / map.rows) * map.step
        height: map.implicitHeight
        hoverEnabled: true
        cursorShape: containsMouse && map.keyAt(mouseX, mouseY).charAt(0) !== "_" ? Qt.PointingHandCursor : Qt.ArrowCursor
        onPositionChanged: { map.hoverPos = Qt.point(mouseX, mouseY); map.hovered(map.keyAt(mouseX, mouseY)); }
        onExited: map.hovered("")
        onClicked: {
            var k = map.keyAt(mouseX, mouseY);
            if (k.charAt(0) !== "_") map.picked(k);
        }
    }
}
