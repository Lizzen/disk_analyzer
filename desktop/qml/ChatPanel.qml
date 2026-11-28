import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L

// Panel deslizante del asistente de IA.
Rectangle {
    id: panel
    property bool open: false
    property int editIndex: -1          // mensaje del usuario que se está editando
    signal openSettings()
    readonly property var th: Theme.t
    readonly property var current: Chat.providers.find(p => p.id === Chat.provider) || ({ label: Chat.provider })

    function show() { open = true; Qt.callLater(() => input.forceActiveFocus()); }
    function hide() { open = false; }
    function ask(text) { show(); Chat.send(text); }

    width: 440
    color: th.side
    visible: x < parent.width
    x: open ? parent.width - width : parent.width
    Behavior on x { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
    Rectangle { width: 1; height: parent.height; color: panel.th.line2 }
    // sombra simple a la izquierda
    Rectangle {
        x: -18; width: 18; height: parent.height
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: "transparent" }
            GradientStop { position: 1; color: Qt.rgba(0, 0, 0, panel.th.light ? 0.08 : 0.35) }
        }
    }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onWheel: (w) => w.accepted = false }

    Keys.onEscapePressed: panel.hide()

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Rectangle {
                width: 24; height: 24; radius: 7
                color: panel.th.accent
                Icon { anchors.centerIn: parent; d: L.ICON.spark; size: 14; stroke: 1.3; color: panel.th.onAccent }
            }
            Text { text: "Asistente"; color: panel.th.text; font.pixelSize: 15; font.weight: Font.DemiBold }
            Item { Layout.fillWidth: true }
            Repeater {
                model: [{ icon: L.ICON.trash, tip: "Borrar conversación", act: "clear" }, { icon: L.ICON.close, tip: "Cerrar (Esc)", act: "close" }]
                delegate: Rectangle {
                    required property var modelData
                    width: 28; height: 28; radius: 7
                    color: hdrMouse.containsMouse ? panel.th.raised : "transparent"
                    Icon { anchors.centerIn: parent; d: modelData.icon; size: 14; color: panel.th.muted }
                    MouseArea {
                        id: hdrMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        ToolTip.visible: containsMouse; ToolTip.delay: 400; ToolTip.text: modelData.tip
                        onClicked: modelData.act === "clear" ? Chat.clear() : panel.hide()
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            // proveedor actual
            Rectangle {
                implicitWidth: provRow.implicitWidth + 18
                implicitHeight: 26
                radius: 13
                color: provMouse.containsMouse ? panel.th.raised : "transparent"
                border.color: panel.th.line2
                Row {
                    id: provRow
                    anchors.centerIn: parent
                    spacing: 6
                    Rectangle {
                        width: 7; height: 7; radius: 3.5
                        anchors.verticalCenter: parent.verticalCenter
                        color: panel.current.available === true ? panel.th.cats["Desarrollo (compilados)"]
                             : panel.current.available === false ? panel.th.danger : panel.th.dim
                    }
                    Text { text: panel.current.label; color: panel.th.muted; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
                    Icon { d: L.ICON.chevDown; size: 10; color: panel.th.muted; anchors.verticalCenter: parent.verticalCenter }
                }
                MouseArea {
                    id: provMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { Chat.refreshStatus(); provMenu.open(); }
                }
                Popup {
                    id: provMenu
                    y: parent.height + 6
                    width: 260
                    padding: 6
                    background: Rectangle { radius: 10; color: panel.th.raised; border.color: panel.th.line2 }
                    contentItem: Column {
                        spacing: 2
                        Repeater {
                            model: Chat.providers
                            delegate: Rectangle {
                                required property var modelData
                                width: 248; height: 34; radius: 7
                                color: itemMouse.containsMouse ? panel.th.surface : "transparent"
                                Row {
                                    anchors.verticalCenter: parent.verticalCenter
                                    x: 10
                                    spacing: 9
                                    Rectangle {
                                        width: 7; height: 7; radius: 3.5
                                        anchors.verticalCenter: parent.verticalCenter
                                        color: modelData.available === true ? panel.th.cats["Desarrollo (compilados)"]
                                             : modelData.available === false ? panel.th.danger : panel.th.dim
                                    }
                                    Text { text: modelData.label; color: panel.th.text; anchors.verticalCenter: parent.verticalCenter }
                                    Text {
                                        text: modelData.needsKey && !modelData.hasKey ? "sin clave" : ""
                                        color: panel.th.dim; font.pixelSize: 11
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }
                                Icon {
                                    visible: modelData.id === Chat.provider
                                    anchors.right: parent.right; anchors.rightMargin: 10
                                    anchors.verticalCenter: parent.verticalCenter
                                    d: L.ICON.check; size: 13; stroke: 2; color: panel.th.accentText
                                }
                                MouseArea {
                                    id: itemMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: { Chat.setProvider(modelData.id); provMenu.close(); }
                                }
                            }
                        }
                        Rectangle { width: 248; height: 1; color: panel.th.line }
                        Rectangle {
                            width: 248; height: 34; radius: 7
                            color: cfgMouse.containsMouse ? panel.th.surface : "transparent"
                            Text { x: 10; anchors.verticalCenter: parent.verticalCenter; text: "Configurar claves y modelos…"; color: panel.th.muted }
                            MouseArea { id: cfgMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { provMenu.close(); panel.openSettings(); } }
                        }
                    }
                }
            }
            // modelo del proveedor actual
            Rectangle {
                id: modelChip
                readonly property bool autoOk: Chat.provider === "lmstudio" || Chat.provider === "llamacpp"
                readonly property var options: {
                    var m = (panel.current.models || []).slice();
                    if (panel.current.model && m.indexOf(panel.current.model) < 0) m.unshift(panel.current.model);
                    if (autoOk && m.indexOf("") < 0) m.unshift("");
                    return m;
                }
                Layout.fillWidth: true
                Layout.maximumWidth: implicitWidth
                implicitWidth: modelRow.implicitWidth + 18
                implicitHeight: 26
                radius: 13
                color: modelMouse.containsMouse ? panel.th.raised : "transparent"
                border.color: panel.th.line2
                Row {
                    id: modelRow
                    anchors.centerIn: parent
                    spacing: 6
                    Icon { d: L.ICON.chip; size: 12; color: panel.th.muted; anchors.verticalCenter: parent.verticalCenter }
                    Text {
                        width: Math.min(implicitWidth, 190)
                        elide: Text.ElideMiddle
                        text: panel.current.model || (modelChip.autoOk ? "Automático" : "Sin modelo")
                        color: panel.th.muted
                        font.pixelSize: 12
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Icon { d: L.ICON.chevDown; size: 10; color: panel.th.muted; anchors.verticalCenter: parent.verticalCenter }
                }
                MouseArea {
                    id: modelMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: modelMenu.open()
                }
                Popup {
                    id: modelMenu
                    y: parent.height + 6
                    width: 300
                    padding: 6
                    background: Rectangle { radius: 10; color: panel.th.raised; border.color: panel.th.line2 }
                    contentItem: Column {
                        spacing: 2
                        ListView {
                            width: 288
                            height: Math.min(contentHeight, 300)
                            clip: true
                            model: modelChip.options
                            boundsBehavior: Flickable.StopAtBounds
                            ScrollBar.vertical: ScrollBar { visible: size < 1.0 }
                            delegate: Rectangle {
                                required property string modelData
                                width: 288; height: 32; radius: 7
                                color: optMouse.containsMouse ? panel.th.surface : "transparent"
                                Text {
                                    x: 10; width: parent.width - 40
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: modelData === "" ? "Automático (el que esté cargado)" : modelData
                                    color: panel.th.text
                                    elide: Text.ElideMiddle
                                }
                                Icon {
                                    visible: modelData === (panel.current.model || "")
                                    anchors.right: parent.right; anchors.rightMargin: 10
                                    anchors.verticalCenter: parent.verticalCenter
                                    d: L.ICON.check; size: 13; stroke: 2; color: panel.th.accentText
                                }
                                MouseArea {
                                    id: optMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: { Chat.saveModel(Chat.provider, modelData); modelMenu.close(); }
                                }
                            }
                        }
                        Text {
                            visible: modelChip.options.length === 0
                            x: 10
                            text: "Sin modelos todavía"
                            color: panel.th.dim
                        }
                        Rectangle { width: 288; height: 1; color: panel.th.line }
                        Rectangle {
                            width: 288; height: 34; radius: 7
                            color: loadMouse.containsMouse ? panel.th.surface : "transparent"
                            Row {
                                x: 10; spacing: 8
                                anchors.verticalCenter: parent.verticalCenter
                                Icon { d: L.ICON.refresh; size: 13; color: panel.th.muted; anchors.verticalCenter: parent.verticalCenter }
                                Text {
                                    text: panel.current.loadingModels ? "Consultando…"
                                        : panel.current.local ? "Buscar modelos en el servidor local"
                                        : "Consultar los modelos de tu clave"
                                    color: panel.th.muted
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }
                            MouseArea { id: loadMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Chat.loadModels(Chat.provider) }
                        }
                    }
                }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: panel.th.line }

        // ── conversación ──
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ListView {
                id: msgs
                anchors.fill: parent
                clip: true
                spacing: 6
                model: Chat.messages
                boundsBehavior: Flickable.StopAtBounds
                onCountChanged: {
                    if (panel.editIndex >= count) panel.editIndex = -1;
                    Qt.callLater(positionViewAtEnd);
                }
                onContentHeightChanged: if (atYEnd || Chat.busy) Qt.callLater(positionViewAtEnd)
                ScrollBar.vertical: ScrollBar { visible: size < 1.0; contentItem: Rectangle { implicitWidth: 5; radius: 3; color: panel.th.line2 } }

                delegate: Item {
                    id: msg
                    required property var modelData
                    required property int index
                    readonly property bool mine: modelData.role === "user"
                    readonly property bool editing: panel.editIndex === index
                    readonly property bool lastReply: !mine && index === msgs.count - 1
                    readonly property bool hasActions: !modelData.pending && !editing
                    width: msgs.width
                    height: (editing ? editor.height : bubble.height) + (hasActions ? 30 : 8)

                    function startEdit() { panel.editIndex = index; }
                    onEditingChanged: if (editing) {
                        editArea.text = modelData.text;
                        editArea.forceActiveFocus();
                        editArea.cursorPosition = editArea.length;
                    }
                    function submitEdit() {
                        var t = editArea.text.trim();
                        if (t === "") return;
                        panel.editIndex = -1;
                        Chat.editMessage(index, t);
                        input.forceActiveFocus();
                    }
                    function cancelEdit() { panel.editIndex = -1; input.forceActiveFocus(); }

                    HoverHandler { id: msgHover }

                    // ── edición de una pregunta ya enviada ──
                    Rectangle {
                        id: editor
                        visible: msg.editing
                        width: parent.width
                        height: visible ? editCol.implicitHeight + 20 : 0
                        radius: 10
                        color: panel.th.surface
                        border.color: panel.th.curRing
                        ColumnLayout {
                            id: editCol
                            x: 12; y: 10
                            width: parent.width - 24
                            spacing: 8
                            TextArea {
                                id: editArea
                                Layout.fillWidth: true
                                wrapMode: TextArea.Wrap
                                background: null
                                leftPadding: 0; rightPadding: 0; topPadding: 0; bottomPadding: 0
                                color: panel.th.text
                                selectionColor: panel.th.curRing
                                font.pixelSize: 13
                                Keys.onReturnPressed: (e) => {
                                    if (e.modifiers & Qt.ShiftModifier) { e.accepted = false; return; }
                                    msg.submitEdit();
                                }
                                Keys.onEscapePressed: msg.cancelEdit()
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Text {
                                    Layout.fillWidth: true
                                    text: msg.index < msgs.count - 2 ? "Lo que viene después se sustituirá" : ""
                                    color: panel.th.dim
                                    font.pixelSize: 11
                                    elide: Text.ElideRight
                                }
                                Button2 { text: "Cancelar"; compact: true; onClicked: msg.cancelEdit() }
                                Button2 {
                                    text: "Enviar"; kind: "primary"; compact: true
                                    enabled2: editArea.text.trim() !== ""
                                    onClicked: msg.submitEdit()
                                }
                            }
                        }
                    }

                    // ── acciones: editar / reenviar / regenerar ──
                    Row {
                        id: actions
                        visible: msg.hasActions
                        anchors.top: bubble.bottom
                        anchors.topMargin: 4
                        anchors.right: msg.mine ? parent.right : undefined
                        spacing: 2
                        opacity: msgHover.hovered || msg.lastReply ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: 120 } }
                        Repeater {
                            model: msg.mine
                                ? [{ icon: L.ICON.edit, tip: "Editar y reenviar", act: "edit" },
                                   { icon: L.ICON.refresh, tip: "Reenviar", act: "resend" }]
                                : [{ icon: L.ICON.refresh, tip: "Regenerar respuesta", act: "resend" }]
                            delegate: Rectangle {
                                required property var modelData
                                width: 24; height: 22; radius: 6
                                color: actMouse.containsMouse ? panel.th.raised : "transparent"
                                Icon { anchors.centerIn: parent; d: modelData.icon; size: 13; color: actMouse.containsMouse ? panel.th.text : panel.th.dim }
                                MouseArea {
                                    id: actMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    ToolTip.visible: containsMouse; ToolTip.delay: 400; ToolTip.text: modelData.tip
                                    onClicked: modelData.act === "edit" ? msg.startEdit() : Chat.resend(msg.index)
                                }
                            }
                        }
                    }

                    Rectangle {
                        id: bubble
                        visible: !msg.editing
                        anchors.right: msg.mine ? parent.right : undefined
                        width: msg.mine ? Math.min(parent.width * 0.85, body.implicitWidth + 26) : parent.width
                        height: body.implicitHeight + (msg.mine ? 18 : 4)
                        radius: 10
                        color: msg.mine ? panel.th.raised : "transparent"
                        border.width: msg.modelData.error ? 1 : 0
                        border.color: panel.th.danger

                        TextEdit {
                            id: body
                            x: msg.mine ? 13 : 0
                            y: msg.mine ? 9 : 2
                            width: msg.mine ? Math.min(msgs.width * 0.85 - 26, implicitWidth) : parent.width
                            readOnly: true
                            selectByMouse: true
                            wrapMode: TextEdit.Wrap
                            textFormat: msg.mine || msg.modelData.error ? TextEdit.PlainText : TextEdit.MarkdownText
                            text: msg.modelData.pending ? "Pensando…" : msg.modelData.text
                            color: msg.modelData.error ? panel.th.danger : msg.modelData.pending ? panel.th.dim : panel.th.text
                            selectionColor: panel.th.curRing
                            font.pixelSize: 13
                            onLinkActivated: (link) => Qt.openUrlExternally(link)
                        }
                    }
                }
            }

            // sugerencias cuando no hay conversación
            ColumnLayout {
                anchors.centerIn: parent
                width: parent.width - 20
                visible: msgs.count === 0
                spacing: 10
                Text {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    color: panel.th.muted
                    text: Scan.info.hasResult
                        ? "Pregúntame sobre tu disco. Conozco el último análisis: carpetas, archivos grandes y duplicados."
                        : "Analiza una unidad para que pueda darte consejos concretos sobre tu disco."
                }
                Repeater {
                    model: ["¿Qué puedo borrar sin riesgo?", "¿Qué es lo que más ocupa?", "¿Los duplicados son seguros de borrar?"]
                    delegate: Rectangle {
                        required property string modelData
                        Layout.alignment: Qt.AlignHCenter
                        implicitWidth: sugText.implicitWidth + 24
                        implicitHeight: 32
                        radius: 16
                        color: sugMouse.containsMouse ? panel.th.raised : "transparent"
                        border.color: panel.th.line2
                        Text { id: sugText; anchors.centerIn: parent; text: modelData; color: panel.th.text }
                        MouseArea { id: sugMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Chat.send(modelData) }
                    }
                }
            }
        }

        // ── entrada ──
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: Math.min(140, input.implicitHeight + 20)
            radius: 10
            color: panel.th.surface
            border.color: input.activeFocus ? panel.th.curRing : panel.th.line2

            RowLayout {
                anchors.fill: parent
                anchors.margins: 6
                anchors.leftMargin: 12
                spacing: 8
                ScrollView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    TextArea {
                        id: input
                        placeholderText: "Escribe tu pregunta. Intro envía, ↑ edita la anterior"
                        placeholderTextColor: panel.th.dim
                        color: panel.th.text
                        wrapMode: TextArea.Wrap
                        background: null
                        leftPadding: 0
                        selectionColor: panel.th.curRing
                        font.pixelSize: 13
                        Keys.onReturnPressed: (e) => {
                            if (e.modifiers & Qt.ShiftModifier) { e.accepted = false; return; }
                            if (!Chat.busy && text.trim() !== "") { Chat.send(text); text = ""; }
                        }
                        // ↑ con la entrada vacía: editar la última pregunta
                        Keys.onUpPressed: (e) => {
                            if (text !== "") { e.accepted = false; return; }
                            for (var i = Chat.messages.length - 1; i >= 0; i--)
                                if (Chat.messages[i].role === "user") { panel.editIndex = i; msgs.positionViewAtIndex(i, ListView.Contain); return; }
                            e.accepted = false;
                        }
                        Keys.onEscapePressed: panel.hide()
                    }
                }
                Rectangle {
                    Layout.alignment: Qt.AlignBottom
                    width: 32; height: 32; radius: 8
                    readonly property bool canSend: input.text.trim() !== ""
                    color: Chat.busy ? panel.th.raised : canSend ? panel.th.accent : panel.th.raised
                    Icon {
                        anchors.centerIn: parent
                        d: Chat.busy ? L.ICON.stop : "M8 13V3 M3.5 7.5L8 3l4.5 4.5"
                        size: 15
                        stroke: 1.7
                        color: Chat.busy ? panel.th.text : parent.canSend ? panel.th.onAccent : panel.th.dim
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (Chat.busy) Chat.stop();
                            else if (parent.canSend) { Chat.send(input.text); input.text = ""; }
                        }
                    }
                }
            }
        }
    }
}
