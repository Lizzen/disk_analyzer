import QtQuick
import QtQuick.Layouts

// Lista de atajos de teclado (Ajustes y ventana de ayuda F1).
GridLayout {
    id: grid
    readonly property var th: Theme.t
    columns: 2
    columnSpacing: 18
    rowSpacing: 9

    Repeater {
        model: [
            ["1 … 6", "Ir a Archivos, Carpetas, Duplicados, Limpieza, Riesgos o Sistema"],
            ["Ctrl K", "Abrir o cerrar el asistente"],
            ["Ctrl ,", "Abrir los ajustes"],
            ["Ctrl B", "Contraer o expandir el menú lateral"],
            ["Ctrl J", "Ocultar o mostrar el panel derecho"],
            ["F5", "Volver a analizar la unidad"],
            ["/", "Filtrar la lista por nombre o ruta"],
            ["↑ ↓", "Moverse por la lista"],
            ["Espacio", "Marcar o desmarcar el archivo"],
            ["Intro", "Abrir su carpeta en el " + Plat.t.fileManager],
            ["Supr", "Mover a la papelera los marcados (o el actual)"],
            ["Mayús+Supr", "Eliminar para siempre (pide confirmación)"],
            ["Menú", "Opciones del archivo (también clic derecho)"],
            ["Esc", "Quitar marcas y filtros"],
            ["F1", "Ver esta lista"]
        ]
        delegate: Item {
            required property var modelData
            Layout.columnSpan: 2
            Layout.fillWidth: true
            implicitHeight: 20
            KeyCap { text: parent.modelData[0]; anchors.verticalCenter: parent.verticalCenter }
            Text {
                x: 90
                anchors.verticalCenter: parent.verticalCenter
                text: parent.modelData[1]
                color: grid.th.muted
            }
        }
    }
}
