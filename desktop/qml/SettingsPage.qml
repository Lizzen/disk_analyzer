import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "labels.js" as L
import "docs.js" as Docs

// Ajustes en secciones plegables: apariencia, asistente, parámetros del chat,
// documentación, atajos y acerca de.
Item {
    id: page
    readonly property var th: Theme.t
    readonly property var currentTheme: Theme.themes.find(t => t.id === Theme.currentId) || ({ label: "" })
    readonly property var currentProvider: Chat.providers.find(p => p.id === Chat.provider) || ({ label: "", model: "" })

    function showAi() {
        aiSection.expand();
        Qt.callLater(() => flick.contentY = Math.max(0, aiSection.y - 10));
    }

    component ThemeCard: Rectangle {
        id: card
        required property var modelData
        readonly property bool on: Theme.currentId === modelData.id
        width: 176
        height: 136
        radius: 10
        color: "transparent"
        border.width: on ? 2 : 1
        border.color: on ? page.th.accentText : mouse.containsMouse ? page.th.line2 : page.th.line

        // miniatura del diseño con los colores del tema
        Rectangle {
            x: 7; y: 7
            width: parent.width - 14
            height: 88
            radius: 6
            color: card.modelData.bg
            clip: true
            ThemeBackdrop {
                anchors.fill: parent
                anchors.topMargin: 10
                anchors.leftMargin: 28
                anchors.rightMargin: 38
                tones: card.modelData.backdrop ?? null
            }
            Rectangle { width: parent.width; height: 10; color: card.modelData.rail }
            Rectangle { y: 10; width: 28; height: parent.height - 10; color: card.modelData.rail }
            Rectangle { x: parent.width - 38; y: 10; width: 38; height: parent.height - 10; color: card.modelData.side }
            Rectangle { x: 5; y: 17; width: 18; height: 4; radius: 2; color: card.modelData.line }
            Rectangle { x: 5; y: 25; width: 15; height: 3; radius: 1; color: card.modelData.line }
            Rectangle { x: 5; y: 31; width: 17; height: 3; radius: 1; color: card.modelData.line }
            Rectangle { x: 35; y: 16; width: 26; height: 8; radius: 2; color: card.modelData.text; opacity: 0.85 }
            Grid {
                x: 35; y: 29
                rows: 4
                flow: Grid.TopToBottom
                spacing: 2
                Repeater {
                    model: 32
                    Rectangle {
                        required property int index
                        width: 4; height: 4; radius: 2
                        readonly property int band: Math.floor(index / 4)
                        color: band < card.modelData.swatch.length ? card.modelData.swatch[band] : "transparent"
                        border.width: band < card.modelData.swatch.length ? 0 : 1
                        border.color: card.modelData.line
                    }
                }
            }
            Repeater {
                model: 3
                Rectangle {
                    required property int index
                    x: 35; y: 56 + index * 9
                    width: parent.width - 80; height: 6; radius: 2
                    color: index === 0 ? Qt.alpha(card.modelData.accent, 0.18) : "transparent"
                    Rectangle { x: 3; y: 2; width: 3; height: 3; radius: 1.5; color: card.modelData.swatch[index] }
                    Rectangle { x: 9; y: 2; width: parent.width * 0.4; height: 2; radius: 1; color: card.modelData.muted }
                }
            }
            Rectangle { x: parent.width - 33; y: 17; width: 28; height: 4; radius: 2; color: card.modelData.muted }
            Rectangle { x: parent.width - 33; y: 27; width: 28; height: 6; radius: 2; color: card.modelData.accent }
        }

        RowLayout {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 11
            anchors.bottomMargin: 10
            Text { text: card.modelData.label; color: page.th.text; Layout.fillWidth: true; elide: Text.ElideRight }
            Icon { visible: card.on; d: L.ICON.check; size: 13; stroke: 2; color: page.th.accentText }
        }

        MouseArea {
            id: mouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: Theme.setTheme(card.modelData.id)
        }
    }

    // control deslizante con preajustes
    component ParamSlider: ColumnLayout {
        id: ps
        property string title
        property string hint
        property real value
        property real from
        property real to
        property real step
        property var presets: []          // [[etiqueta, valor], ...]
        property string valueText
        signal moved(real v)
        Layout.fillWidth: true
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text { text: ps.title; color: page.th.text; font.weight: Font.Medium }
                Text { text: ps.hint; color: page.th.muted; font.pixelSize: 12; wrapMode: Text.WordWrap; Layout.fillWidth: true }
            }
            Text { text: ps.valueText; color: page.th.accentText; font.pixelSize: 18; font.weight: Font.DemiBold }
        }
        Slider {
            id: slider
            Layout.fillWidth: true
            from: ps.from; to: ps.to; stepSize: ps.step
            value: ps.value
            onMoved: ps.moved(value)
            background: Rectangle {
                x: slider.leftPadding
                y: slider.topPadding + slider.availableHeight / 2 - height / 2
                width: slider.availableWidth
                height: 4
                radius: 2
                color: page.th.track
                Rectangle { width: slider.visualPosition * parent.width; height: parent.height; radius: 2; color: page.th.accentText }
            }
            handle: Rectangle {
                x: slider.leftPadding + slider.visualPosition * (slider.availableWidth - width)
                y: slider.topPadding + slider.availableHeight / 2 - height / 2
                width: 16; height: 16; radius: 8
                color: page.th.text
                border.color: page.th.accentText
                border.width: 2
            }
        }
        Row {
            spacing: 6
            Repeater {
                model: ps.presets
                delegate: Rectangle {
                    required property var modelData
                    readonly property bool on: Math.abs(ps.value - modelData[1]) < ps.step / 2
                    width: presetText.implicitWidth + 20
                    height: 26
                    radius: 13
                    color: on ? Qt.alpha(page.th.accentText, 0.14) : presetMouse.containsMouse ? page.th.raised : "transparent"
                    border.color: on ? page.th.accentText : page.th.line2
                    Text { id: presetText; anchors.centerIn: parent; text: modelData[0]; color: on ? page.th.text : page.th.muted; font.pixelSize: 12 }
                    MouseArea { id: presetMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: ps.moved(modelData[1]) }
                }
            }
        }
    }

    Flickable {
        id: flick
        anchors.fill: parent
        contentHeight: col.implicitHeight + 60
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { visible: size < 1.0; contentItem: Rectangle { implicitWidth: 6; radius: 3; color: page.th.line2 } }

        ColumnLayout {
            id: col
            x: 30; y: 26
            width: parent.width - 60
            spacing: 10

            Text {
                Layout.bottomMargin: 10
                text: "Ajustes"
                color: page.th.text
                font.pixelSize: 26
                font.weight: Font.Light
                font.family: "Segoe UI Variable Display"
            }

            SettingsSection {
                key: "theme"
                title: "Apariencia"
                icon: L.ICON.palette
                summary: "Tema " + page.currentTheme.label
                Text { text: "Oscuros"; color: page.th.muted; font.pixelSize: 12 }
                Flow {
                    Layout.fillWidth: true
                    spacing: 12
                    Repeater { model: Theme.themes.filter(t => !t.light); delegate: ThemeCard {} }
                }
                Text { Layout.topMargin: 6; text: "Claros"; color: page.th.muted; font.pixelSize: 12 }
                Flow {
                    Layout.fillWidth: true
                    spacing: 12
                    Repeater { model: Theme.themes.filter(t => t.light); delegate: ThemeCard {} }
                }
            }

            SettingsSection {
                id: aiSection
                key: "ai"
                title: "Asistente de IA"
                icon: L.ICON.spark
                summary: page.currentProvider.label + (page.currentProvider.model ? ", " + page.currentProvider.model : "")
                Text {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: "Elige el proveedor que usa el chat y configura sus claves y modelos. Los locales funcionan sin internet."
                    color: page.th.muted
                }
                AiSettings { Layout.fillWidth: true }
            }

            SettingsSection {
                key: "params"
                title: "Parámetros del chat"
                icon: L.ICON.sliders
                summary: "Temperatura " + Chat.temperature.toFixed(1).replace(".", ",") + ", " + Chat.maxTokens + " tokens"
                ParamSlider {
                    title: "Temperatura"
                    hint: (Chat.temperature < 0.4 ? "Determinista: respuestas consistentes y precisas"
                         : Chat.temperature < 0.8 ? "Equilibrado entre precisión y creatividad"
                         : Chat.temperature < 1.4 ? "Creativo: respuestas más variadas" : "Experimental: mucha aleatoriedad")
                         + ". Claude y Gemini usan siempre su valor por defecto."
                    value: Chat.temperature
                    from: 0; to: 2; step: 0.1
                    valueText: Chat.temperature.toFixed(1).replace(".", ",")
                    presets: [["Preciso", 0.2], ["Normal", 0.7], ["Creativo", 1.2]]
                    onMoved: (v) => Chat.setTemperature(v)
                }
                Rectangle { Layout.fillWidth: true; Layout.topMargin: 6; Layout.bottomMargin: 6; height: 1; color: page.th.line }
                ParamSlider {
                    title: "Longitud máxima"
                    hint: "Tokens que puede ocupar cada respuesta"
                    value: Chat.maxTokens
                    from: 256; to: 8192; step: 256
                    valueText: Fmt.count(Chat.maxTokens)
                    presets: [["Breve", 512], ["Normal", 2048], ["Extenso", 4096]]
                    onMoved: (v) => Chat.setMaxTokens(Math.round(v))
                }
            }

            SettingsSection {
                key: "docs"
                title: "Documentación"
                icon: L.ICON.book
                summary: "Guía de uso y claves de API"
                Repeater {
                    model: Docs.GUIDES
                    delegate: Rectangle {
                        id: guide
                        required property var modelData
                        property bool open: false
                        Layout.fillWidth: true
                        implicitHeight: gHead.height + (open ? gBody.implicitHeight + 16 : 0)
                        clip: true
                        radius: 10
                        color: "transparent"
                        border.color: page.th.line
                        Behavior on implicitHeight { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
                        Item {
                            id: gHead
                            width: parent.width
                            height: 54
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: guide.open = !guide.open }
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 14
                                anchors.rightMargin: 14
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text { text: guide.modelData.title; color: page.th.text; font.weight: Font.Medium }
                                    Text { text: guide.modelData.subtitle; color: page.th.muted; font.pixelSize: 12 }
                                }
                                Icon { d: L.ICON.chevDown; size: 13; color: page.th.muted; rotation: guide.open ? 180 : 0 }
                            }
                        }
                        ColumnLayout {
                            id: gBody
                            x: 14
                            y: gHead.height
                            width: parent.width - 28
                            spacing: 14
                            Repeater {
                                model: guide.modelData.sections
                                delegate: ColumnLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: 4
                                    Text { text: modelData.heading; color: page.th.text; font.weight: Font.DemiBold }
                                    Text {
                                        Layout.fillWidth: true
                                        text: Plat.fill(modelData.body)
                                        color: page.th.muted
                                        wrapMode: Text.WordWrap
                                        lineHeight: 1.3
                                    }
                                    Text {
                                        visible: !!modelData.link
                                        text: (modelData.linkLabel || "") + " ↗"
                                        color: page.th.accentText
                                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: AppInfo.openUrl(modelData.link) }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            SettingsSection {
                key: "keys"
                title: "Atajos de teclado"
                icon: L.ICON.keyboard
                summary: "F1 los muestra en cualquier momento"
                ShortcutList {}
            }

            SettingsSection {
                key: "about"
                title: "Acerca de"
                icon: L.ICON.info
                summary: "Disk Analyzer " + AppInfo.version
                Text {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    color: page.th.muted
                    text: "Versión " + AppInfo.version + ". Analizador de disco para " + Plat.t.osName + " con asistente de IA. Uso no comercial."
                }
                RowLayout {
                    spacing: 8
                    Button2 { compact: true; icon: L.ICON.folder; text: "Carpeta de registros"; onClicked: AppInfo.openPath(AppInfo.logDir) }
                    Button2 { compact: true; icon: L.ICON.folder; text: "Carpeta de ajustes"; onClicked: AppInfo.openPath(AppInfo.configDir) }
                }
            }
        }
    }
}
