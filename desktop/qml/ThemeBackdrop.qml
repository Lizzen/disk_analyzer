import QtQuick
import QtQuick.Shapes

Shape {
    id: backdrop
    required property var tones
    visible: !!tones
    fillMode: Shape.Stretch

    ShapePath {
        strokeWidth: -1
        fillGradient: LinearGradient {
            x1: 0
            y1: 100
            x2: 100
            y2: 0
            GradientStop { position: 0; color: backdrop.tones?.plum ?? "transparent" }
            GradientStop { position: 0.29; color: backdrop.tones?.fuchsia ?? "transparent" }
            GradientStop { position: 0.68; color: backdrop.tones?.lavender ?? "transparent" }
            GradientStop { position: 0.87; color: backdrop.tones?.pearl ?? "transparent" }
            GradientStop { position: 0.95; color: backdrop.tones?.ice ?? "transparent" }
            GradientStop { position: 1; color: backdrop.tones?.pearl ?? "transparent" }
        }
        PathRectangle { width: 100; height: 100 }
    }
}
