.pragma library

// Nombres visibles de las categorías que produce core/scanner.py
var CAT_NAMES = {
    "Videos": "Vídeos",
    "Imagenes": "Imágenes",
    "Audio": "Audio",
    "Documentos": "Documentos",
    "Instaladores/ISO": "Instaladores e ISO",
    "Temporales/Cache": "Temporales y caché",
    "Desarrollo (compilados)": "Desarrollo",
    "Bases de datos": "Bases de datos",
    "Otros": "Otros"
};

var TAG_NAMES = {
    "Videos": "Vídeo",
    "Imagenes": "Imagen",
    "Audio": "Audio",
    "Documentos": "Documento",
    "Instaladores/ISO": "Instalador",
    "Temporales/Cache": "Temporal",
    "Desarrollo (compilados)": "Desarrollo",
    "Bases de datos": "Base de datos",
    "Otros": "Otros"
};

function catName(key) { return CAT_NAMES[key] || key; }
function tagName(key) { return TAG_NAMES[key] || key; }

// Iconos de trazo en una caja de 16×16 (SVG path)
var ICON = {
    file: "M4 1.5h5l3 3v10H4z M9 1.5v3h3",
    folder: "M1.5 4h5l1.5 1.5h6.5v8h-13z",
    dup: "M3 2h6a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1z M7 5h6a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z",
    trash: "M3 4h10 M6 4V2.5h4V4 M4.5 4l.8 10h5.4l.8-10",
    warn: "M8 1.5l6.5 12h-13z M8 6v3.5 M8 11.5v.5",
    gear: "M8 5.8a2.2 2.2 0 1 0 0 4.4a2.2 2.2 0 1 0 0-4.4z M8 1.5v2 M8 12.5v2 M1.5 8h2 M12.5 8h2 M3.4 3.4l1.4 1.4 M11.2 11.2l1.4 1.4 M3.4 12.6l1.4-1.4 M11.2 4.8l1.4-1.4",
    search: "M7 2a5 5 0 1 0 0 10a5 5 0 1 0 0-10z M11 11l3.5 3.5",
    check: "M3.3 8.3l3 3 6.3-6.7",
    close: "M4 4l8 8 M12 4l-8 8",
    minimize: "M3 8h10",
    maximize: "M3.5 3.5h9v9h-9z",
    restore: "M5.5 3.5h7v7 M3.5 5.5h7v7h-7z",
    refresh: "M13 8a5 5 0 1 1-1.5-3.5 M13 2.5v3h-3",
    stop: "M4.5 4.5h7v7h-7z",
    spark: "M8 2l1.5 4.5L14 8l-4.5 1.5L8 14l-1.5-4.5L2 8l4.5-1.5z",
    open: "M9 2.5h4.5V7 M13.5 2.5L7.5 8.5 M12 9.5v4H2.5V4h4",
    clock: "M8 2a6 6 0 1 0 0 12a6 6 0 1 0 0-12z M8 4.5V8l2.5 1.5",
    sort: "M4 3v10 M2 11l2 2 2-2 M10 4h4 M10 8h3 M10 12h2",
    chevLeft: "M10 3.5L5.5 8l4.5 4.5",
    chevRight: "M6 3.5l4.5 4.5L6 12.5",
    chevUp: "M3.5 10L8 5.5l4.5 4.5",
    chevDown: "M3.5 6L8 10.5 12.5 6",
    panelLeft: "M2.5 3h11v10h-11z M6.5 3v10",
    panelRight: "M2.5 3h11v10h-11z M9.5 3v10"
};

// Paso "redondo" para que cada punto del mapa valga una cifra legible
var GB = 1024 * 1024 * 1024;
var UNIT_STEPS = [0.01, 0.02, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000];

function niceUnit(rawBytes) {
    var gb = rawBytes / GB;
    for (var i = 0; i < UNIT_STEPS.length; i++)
        if (UNIT_STEPS[i] >= gb) return UNIT_STEPS[i] * GB;
    return UNIT_STEPS[UNIT_STEPS.length - 1] * GB;
}

function unitText(bytes) {
    var gb = bytes / GB;
    if (gb >= 1000) return (gb / 1024).toLocaleString(Qt.locale("es_ES"), 'f', gb % 1024 ? 1 : 0) + " TB";
    if (gb >= 1) return Math.round(gb) + " GB";
    return Math.round(gb * 1024) + " MB";
}
