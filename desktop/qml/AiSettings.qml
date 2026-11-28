import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L

// Ajustes del asistente: una fila por proveedor (elegir, estado, probar) que se
// despliega para la clave, el modelo y, en llama.cpp, la dirección del servidor.
ColumnLayout {
    id: ai
    readonly property var th: Theme.t
    property string openId: ""
    spacing: 6

    Component.onCompleted: Chat.refreshStatus()

    component Field: Rectangle {
        property alias field: tf
        property alias placeholder: tf.placeholderText
        property bool secret: false
        signal accepted()
        Layout.fillWidth: true
        implicitHeight: 32
        radius: 7
        color: "transparent"
        border.color: tf.activeFocus ? ai.th.curRing : ai.th.line2
        TextField {
            id: tf
            anchors.fill: parent
            leftPadding: 10
            echoMode: parent.secret ? TextInput.Password : TextInput.Normal
            placeholderTextColor: ai.th.dim
            color: ai.th.text
            background: null
            font.pixelSize: 13
            Keys.onReturnPressed: parent.accepted()
        }
    }

    Repeater {
        model: Chat.providers
        delegate: Rectangle {
            id: card
            required property var modelData
            readonly property var p: modelData
            readonly property bool active: Chat.provider === p.id
            readonly property bool open: ai.openId === p.id
            Layout.fillWidth: true
            implicitHeight: 48 + (open ? details.implicitHeight + 14 : 0)
            clip: true
            radius: 9
            color: open || rowMouse.containsMouse ? ai.th.raised : "transparent"
            border.color: active ? ai.th.curRing : ai.th.line
            Behavior on implicitHeight { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }

            MouseArea {
                id: rowMouse
                width: parent.width
                height: 48
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: ai.openId = card.open ? "" : card.p.id
            }

            RowLayout {
                x: 14
                width: parent.width - 28
                height: 48
                spacing: 10
                // usar este proveedor
                Rectangle {
                    width: 16; height: 16; radius: 8
                    color: "transparent"
                    border.width: card.active ? 5 : 1.5
                    border.color: card.active ? ai.th.accentText : ai.th.line2
                    MouseArea {
                        anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor
                        ToolTip.visible: containsMouse; ToolTip.delay: 400; ToolTip.text: "Usar en el chat"
                        hoverEnabled: true
                        onClicked: Chat.setProvider(card.p.id)
                    }
                }
                Text { text: card.p.label; color: ai.th.text; font.weight: card.active ? Font.DemiBold : Font.Normal }
                Text {
                    Layout.fillWidth: true
                    text: card.p.model || (card.p.local ? "modelo automático" : "")
                    color: ai.th.dim
                    font.pixelSize: 12
                    elide: Text.ElideMiddle
                }
                Rectangle {
                    width: 8; height: 8; radius: 4
                    color: card.p.available === true ? ai.th.cats["Desarrollo (compilados)"]
                         : card.p.available === false ? ai.th.danger : ai.th.dim
                }
                Text {
                    Layout.maximumWidth: 260
                    elide: Text.ElideRight
                    text: card.p.available === true ? "Disponible"
                        : card.p.available === false ? (card.p.needsKey && !card.p.hasKey ? "Falta la clave" : "No disponible")
                        : "Sin comprobar"
                    color: ai.th.muted
                    font.pixelSize: 12
                }
                Icon { d: L.ICON.chevDown; size: 12; color: ai.th.muted; rotation: card.open ? 180 : 0 }
            }

            ColumnLayout {
                id: details
                x: 44
                y: 50
                width: parent.width - 60
                spacing: 10
                opacity: card.open ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: 140 } }

                Text {
                    visible: card.p.available === false && card.p.reason !== ""
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: card.p.reason
                    color: ai.th.danger
                    font.pixelSize: 12
                }

                // clave de API
                RowLayout {
                    visible: card.p.needsKey
                    Layout.fillWidth: true
                    spacing: 8
                    Text { text: "Clave de API"; color: ai.th.muted; Layout.preferredWidth: 110 }
                    Field {
                        id: keyField
                        secret: true
                        placeholder: card.p.hasKey ? "Guardada. Escribe otra para cambiarla" : "Pega aquí tu clave"
                        onAccepted: if (field.text) { Chat.saveKey(card.p.id, field.text); field.text = ""; }
                    }
                    Button2 {
                        compact: true; kind: "primary"; text: "Guardar"
                        enabled2: keyField.field.text !== ""
                        onClicked: { Chat.saveKey(card.p.id, keyField.field.text); keyField.field.text = ""; }
                    }
                    Button2 { compact: true; kind: "flat"; visible: card.p.hasKey; text: "Quitar"; onClicked: Chat.saveKey(card.p.id, "") }
                }

                // dirección del servidor (llama.cpp)
                RowLayout {
                    visible: card.p.id === "llamacpp"
                    Layout.fillWidth: true
                    spacing: 8
                    Text { text: "Servidor"; color: ai.th.muted; Layout.preferredWidth: 110 }
                    Field {
                        id: urlField
                        placeholder: "http://127.0.0.1:9931 (predeterminado)"
                        Component.onCompleted: field.text = card.p.baseUrl
                        onAccepted: Chat.saveBaseUrl(field.text)
                    }
                    Button2 { compact: true; text: "Guardar"; onClicked: Chat.saveBaseUrl(urlField.field.text) }
                }

                // modelo
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Text { text: "Modelo"; color: ai.th.muted; Layout.preferredWidth: 110 }
                    ThemedCombo {
                        Layout.fillWidth: true
                        readonly property var options: {
                            var m = card.p.models.slice();
                            if (card.p.local && card.p.id !== "ollama" && m.indexOf("") < 0) m.unshift("");
                            if (card.p.model && m.indexOf(card.p.model) < 0) m.unshift(card.p.model);
                            return m;
                        }
                        model: options.map(m => m === "" ? "Automático (el que esté cargado)" : m)
                        currentIndex: Math.max(0, options.indexOf(card.p.model))
                        onActivated: (i) => Chat.saveModel(card.p.id, options[i])
                    }
                    Button2 {
                        compact: true
                        kind: "flat"
                        icon: L.ICON.refresh
                        text: card.p.loadingModels ? "Consultando…" : card.p.local ? "Buscar en el servidor" : "Consultar API"
                        enabled2: !card.p.loadingModels && (!card.p.needsKey || card.p.hasKey)
                        onClicked: Chat.loadModels(card.p.id)
                    }
                }

                RowLayout {
                    spacing: 8
                    Button2 { compact: true; text: "Probar conexión"; onClicked: Chat.testProvider(card.p.id) }
                    Button2 {
                        compact: true
                        kind: card.active ? "flat" : "primary"
                        text: card.active ? "En uso en el chat" : "Usar en el chat"
                        enabled2: !card.active
                        onClicked: Chat.setProvider(card.p.id)
                    }
                }
            }
        }
    }

    Text {
        Layout.fillWidth: true
        Layout.topMargin: 4
        wrapMode: Text.WordWrap
        color: ai.th.dim
        font.pixelSize: 12
        text: "Las claves se guardan en el Administrador de credenciales de Windows, no en archivos. "
            + "Con un proveedor en la nube se envía un resumen del análisis (rutas y tamaños), nunca el contenido de tus archivos."
    }
}
