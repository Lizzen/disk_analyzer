import QtQuick
import QtQuick.Controls.Basic
import "labels.js" as L

// Desplegable con los colores del tema.
ComboBox {
    id: combo
    readonly property var th: Theme.t
    implicitHeight: 32
    font.pixelSize: 13

    background: Rectangle {
        radius: 7
        color: combo.hovered ? combo.th.raised : "transparent"
        border.color: combo.activeFocus ? combo.th.curRing : combo.th.line2
    }
    contentItem: Text {
        leftPadding: 10
        rightPadding: 28
        text: combo.displayText
        color: combo.enabled ? combo.th.text : combo.th.dim
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        font: combo.font
    }
    indicator: Icon {
        x: combo.width - width - 10
        y: (combo.height - height) / 2
        d: L.ICON.chevDown
        size: 12
        color: combo.th.muted
    }
    delegate: ItemDelegate {
        id: opt
        required property var modelData
        required property int index
        width: combo.width - 8
        height: 30
        highlighted: combo.highlightedIndex === index
        contentItem: Text {
            text: typeof opt.modelData === "string" ? opt.modelData : opt.modelData[combo.textRole]
            color: combo.th.text
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
            font: combo.font
        }
        background: Rectangle {
            radius: 6
            color: opt.highlighted ? combo.th.surface : "transparent"
        }
    }
    popup: Popup {
        y: combo.height + 4
        width: combo.width
        implicitHeight: Math.min(contentItem.implicitHeight + 8, 320)
        padding: 4
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: combo.popup.visible ? combo.delegateModel : null
            currentIndex: combo.highlightedIndex
            ScrollBar.vertical: ScrollBar { visible: size < 1.0 }
        }
        background: Rectangle { radius: 8; color: combo.th.raised; border.color: combo.th.line2 }
    }
}
