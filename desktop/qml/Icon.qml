import QtQuick
import QtQuick.Shapes

// Icono de trazo definido en una caja de 16×16 y escalado a `size`.
Item {
    id: root
    property string d: ""
    property color color: "white"
    property real size: 16
    property real stroke: 1.4

    implicitWidth: size
    implicitHeight: size

    Shape {
        width: 16; height: 16
        preferredRendererType: Shape.CurveRenderer
        transform: Scale { xScale: root.size / 16; yScale: root.size / 16 }
        ShapePath {
            strokeColor: root.color
            strokeWidth: root.stroke
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: root.d }
        }
    }
}
