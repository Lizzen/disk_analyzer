"""Temas de la interfaz de escritorio.

Cada tema se define con unos pocos colores base (fondo, raíl, texto, acento y,
opcionalmente, paleta de categorías). El resto de tokens se derivan de ellos y
se ajustan automáticamente para cumplir los contrastes mínimos de WCAG:

- texto secundario (``muted``) >= 4.5:1 sobre fondo, raíl y panel lateral
- texto terciario (``dim``)     >= 3.0:1
- colores de categoría          >= 3.0:1 sobre el fondo (elementos gráficos)
- texto de etiquetas de tipo    >= 4.5:1 sobre su fondo teñido

El módulo no depende de Qt: devuelve diccionarios planos que la capa QML
consume como propiedades.
"""

from __future__ import annotations

# Claves exactas que produce core/scanner.py
CATEGORIES: tuple[str, ...] = (
    "Videos",
    "Imagenes",
    "Audio",
    "Documentos",
    "Instaladores/ISO",
    "Temporales/Cache",
    "Desarrollo (compilados)",
    "Bases de datos",
    "Otros",
)

DEFAULT_THEME = "grafito"


# ── Utilidades de color ────────────────────────────────────────────────────

def _rgb(color: str) -> tuple[int, int, int]:
    h = color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)


def mix(a: str, b: str, t: float) -> str:
    """Interpola de ``a`` (t=0) a ``b`` (t=1)."""
    return _hex(x + (y - x) * t for x, y in zip(_rgb(a), _rgb(b)))


def luminance(color: str) -> float:
    def channel(c: int) -> float:
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in _rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def ensure_contrast(fg: str, backgrounds: str | list[str], minimum: float, toward: str) -> str:
    """Acerca ``fg`` a ``toward`` hasta alcanzar ``minimum`` contra todos los fondos."""
    bgs = [backgrounds] if isinstance(backgrounds, str) else backgrounds
    color, t = fg, 0.0
    while min(contrast(color, bg) for bg in bgs) < minimum and t < 1.0:
        t = min(1.0, t + 0.04)
        color = mix(fg, toward, t)
    return color


def _best_on(fill: str) -> str:
    """Texto legible sobre un relleno: casi negro o blanco."""
    dark, light = "#0a0b0f", "#ffffff"
    return dark if contrast(dark, fill) >= contrast(light, fill) else light


# ── Paletas de categorías ──────────────────────────────────────────────────

def _cats(*colors: str) -> dict[str, str]:
    assert len(colors) == len(CATEGORIES)
    return dict(zip(CATEGORIES, colors))


#            Videos     Imagenes   Audio      Docs       Instal.    Temp       Desarr.    BBDD       Otros
CATS_DARK = _cats("#b07cff", "#ff7ab6", "#36b4f5", "#f2d04b", "#ff9f43", "#2dd4bf", "#3fcf8e", "#7a8cff", "#8a92a3")
CATS_LIGHT = _cats("#7c3aed", "#d6336c", "#0a7fc2", "#a17800", "#d0670a", "#0d8f80", "#198754", "#4353d6", "#6b7280")
CATS_BLACK = _cats("#a855f7", "#ec4899", "#38bdf8", "#facc15", "#f97316", "#2dd4bf", "#22c55e", "#818cf8", "#8a8a8a")
CATS_NEON = _cats("#c665f3", "#ff357a", "#0ef0f0", "#ffd23f", "#ffb000", "#5eead4", "#00ff9d", "#7b6cff", "#9a86bb")
CATS_DRACULA = _cats("#bd93f9", "#ff79c6", "#8be9fd", "#f1fa8c", "#ffb86c", "#6fe3c4", "#50fa7b", "#9aa5ff", "#a3a9c7")
CATS_NORD = _cats("#b48ead", "#bf616a", "#88c0d0", "#ebcb8b", "#d08770", "#8fbcbb", "#a3be8c", "#81a1c1", "#8f9bb3")
CATS_TOKYO = _cats("#bb9af7", "#f7768e", "#7dcfff", "#e0af68", "#ff9e64", "#73daca", "#9ece6a", "#7aa2f7", "#828bb8")
CATS_MOCHA = _cats("#cba6f7", "#f5c2e7", "#89dceb", "#f9e2af", "#fab387", "#94e2d5", "#a6e3a1", "#b4befe", "#9399b2")
CATS_GITHUB = _cats("#bc8cff", "#f778ba", "#79c0ff", "#d29922", "#f0883e", "#39c5cf", "#3fb950", "#8b98ff", "#8b949e")


# ── Constructor ────────────────────────────────────────────────────────────

def build_theme(
    theme_id: str,
    label: str,
    *,
    bg: str,
    rail: str,
    text: str,
    accent: str,
    side: str | None = None,
    cats: dict[str, str] | None = None,
    danger: str | None = None,
    warn: str | None = None,
    gradient: bool = False,
) -> dict:
    """Deriva todos los tokens del nuevo diseño a partir de los colores base.

    - ``bg``: área central (lista, mapa de puntos)
    - ``rail``: barra de título, menú lateral y barra de estado
    - ``side``: columna derecha (por defecto, entre ``bg`` y ``rail``)
    """
    light = luminance(bg) > 0.4
    side = side or mix(bg, rail, 0.5)
    backdrop = {}
    # Un pequeño margen compensa el redondeo entre paradas del degradado.
    margin = 0.05 if gradient else 0.0
    if gradient:
        shades = {
            "plum": mix(bg, "#34263F", 0.14 if light else 0.65),
            "fuchsia": mix(bg, "#FF4D91", 0.48 if light else 0.52),
            "lavender": mix(bg, "#B29AE8", 0.40 if light else 0.36),
            "pearl": mix(bg, "#FFF0F5", 0.74 if light else 0.20),
            "ice": mix(bg, "#B9E7F5", 0.42 if light else 0.21),
        }
        backdrop = {name: ensure_contrast(shade, text, 7.0 + margin, bg) for name, shade in shades.items()}
    content_backgrounds = [bg, *backdrop.values()]
    chrome = [*content_backgrounds, rail, side]
    free = mix(bg, text, 0.22)
    if gradient:
        free = ensure_contrast(free, content_backgrounds, 3.0 + margin, text)

    cats = dict(cats or (CATS_LIGHT if light else CATS_DARK))
    cats = {k: ensure_contrast(v, content_backgrounds, 3.0 + margin, text) for k, v in cats.items()}

    # El relleno del botón principal se ajusta lo justo para que su texto sea legible
    on_accent = _best_on(accent)
    away = "#000000" if on_accent == "#ffffff" else "#ffffff"
    accent_fill = ensure_contrast(accent, on_accent, 4.5, away)

    danger = danger or ("#d92d48" if light else "#ff5d6c")
    warn = ensure_contrast(warn or ("#c26a00" if light else "#ff9f43"), chrome, 4.5 + margin, text)

    tags = {}
    for k, c in cats.items():
        tag_bg = mix(bg, c, 0.14)
        tags[k] = {"bg": tag_bg, "fg": ensure_contrast(c, tag_bg, 4.5, text)}

    return {
        "id": theme_id,
        "label": label,
        "light": light,
        # superficies
        "bg": bg,
        **({"backdrop": backdrop} if backdrop else {}),
        "rail": rail,
        "side": side,
        "surface": mix(bg, text, 0.035),   # tarjetas
        "raised": mix(bg, text, 0.075),    # tooltip, barra de acción, chip activo
        "line": mix(bg, text, 0.10),       # separadores
        "line2": mix(bg, text, 0.17),      # bordes de controles
        "track": mix(bg, text, 0.07),      # pista de barras de tamaño
        "free": free,                       # anillo de punto libre en el mapa
        # texto
        "text": text,
        "muted": ensure_contrast(mix(text, bg, 0.40), chrome, 4.5 + margin, text),
        "dim": ensure_contrast(mix(text, bg, 0.58), chrome, 3.0 + margin, text),
        # acento y estados
        "accent": accent_fill,
        "onAccent": on_accent,
        "accentText": ensure_contrast(accent, chrome, 4.5 + margin, text),
        "sel": mix(bg, accent, 0.07),      # fila marcada
        "cur": mix(bg, accent, 0.12),      # fila con el cursor
        "curRing": mix(bg, accent, 0.40),
        "danger": danger,
        "onDanger": _best_on(danger),
        "warn": warn,
        "shadow": "rgba(20,20,40,0.18)" if light else "rgba(0,0,0,0.55)",
        # categorías
        "cats": cats,
        "tags": tags,
    }


# ── Catálogo ───────────────────────────────────────────────────────────────
# Los ids de los temas existentes se mantienen para que la preferencia
# guardada siga funcionando.

_THEMES = [
    # Nuevos
    build_theme("grafito", "Grafito", bg="#14161b", rail="#101216", side="#16181e",
                text="#e9ebf1", accent="#5aa9ff"),
    build_theme("negro", "Negro", bg="#050505", rail="#000000", side="#080808",
                text="#f2f2f2", accent="#f2f2f2", cats=CATS_BLACK, warn="#f97316"),
    build_theme("perlado-oscuro", "Perlado oscuro", bg="#211828", rail="#34263f", side="#2b2035",
                text="#fff0f5", accent="#ff4d91", gradient=True),
    build_theme("perlado-claro", "Perlado claro", bg="#fff0f5", rail="#eee4f8", side="#fcf1f8",
                text="#34263f", accent="#ff4d91", gradient=True),
    # Adaptados
    build_theme("dark-void", "Dark Void", bg="#0f0f17", rail="#0a0a0f",
                text="#f0f0ff", accent="#6366f1"),
    build_theme("midnight-blue", "Midnight Blue", bg="#07111f", rail="#050d1a",
                text="#e2f0ff", accent="#38bdf8"),
    build_theme("forest", "Forest Dark", bg="#091410", rail="#060f08",
                text="#e0ffe8", accent="#34d399"),
    build_theme("dark-premium", "Dark Premium", bg="#121216", rail="#09090b",
                text="#f8f8f2", accent="#6366f1"),
    build_theme("logo-neon", "Profile Neon", bg="#100b1a", rail="#0b0811",
                text="#ebd4fa", accent="#0ef0f0", cats=CATS_NEON, warn="#ffb000"),
    build_theme("logo-crystal", "Crystal Dark", bg="#14102a", rail="#0e0b18",
                text="#e8dff8", accent="#6ecce8"),
    build_theme("logo-dusk", "Crystal Dusk", bg="#252048", rail="#1e1a38",
                text="#e4ddf4", accent="#a890d8"),
    build_theme("dracula", "Dracula", bg="#282a36", rail="#21222c",
                text="#f8f8f2", accent="#bd93f9", cats=CATS_DRACULA,
                danger="#ff5555", warn="#ffb86c"),
    build_theme("nord", "Nord", bg="#2e3440", rail="#292e39",
                text="#eceff4", accent="#88c0d0", cats=CATS_NORD,
                danger="#bf616a", warn="#d08770"),
    build_theme("tokyo-night", "Tokyo Night", bg="#1a1b26", rail="#16161e",
                text="#c0caf5", accent="#7aa2f7", cats=CATS_TOKYO,
                danger="#f7768e", warn="#ff9e64"),
    build_theme("catppuccin-mocha", "Catppuccin Mocha", bg="#1e1e2e", rail="#181825",
                text="#cdd6f4", accent="#cba6f7", cats=CATS_MOCHA,
                danger="#f38ba8", warn="#fab387"),
    build_theme("github-dark", "GitHub Dark", bg="#0d1117", rail="#010409",
                text="#e6edf3", accent="#1f6feb", cats=CATS_GITHUB,
                danger="#da3633", warn="#f0883e"),
    build_theme("light", "Light Vanilla", bg="#fbfbfd", rail="#ececf3",
                text="#1a1a2e", accent="#5558e6"),
    build_theme("logo-pastel", "Profile Pastel", bg="#fdf4ff", rail="#ebd4fa",
                text="#161026", accent="#a342ce"),
    build_theme("logo-mist", "Crystal Mist", bg="#e2d8f0", rail="#d0c3e6",
                text="#12101e", accent="#3d3870"),
]

THEMES: dict[str, dict] = {t["id"]: t for t in _THEMES}


def get_theme(theme_id: str | None) -> dict:
    """Devuelve el tema pedido o el predeterminado si no existe."""
    return THEMES.get(theme_id or "", THEMES[DEFAULT_THEME])
