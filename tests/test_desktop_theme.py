import pytest

from desktop.theme import (
    CATEGORIES, DEFAULT_THEME, THEMES, contrast, get_theme, mix,
)

LEGACY_IDS = {
    "dark-void", "midnight-blue", "forest", "light", "logo-neon", "logo-pastel",
    "dark-premium", "dracula", "nord", "tokyo-night", "catppuccin-mocha",
    "github-dark", "logo-crystal", "logo-dusk", "logo-mist",
}


def _content_backgrounds(theme):
    stops = list(theme.get("backdrop", {}).values())
    backgrounds = {theme["bg"]}
    for start, end in zip(stops, stops[1:]):
        backgrounds.update(mix(start, end, step / 100) for step in range(101))
    return backgrounds


def test_default_and_new_themes_exist():
    assert DEFAULT_THEME == "grafito"
    assert {"grafito", "negro"} <= THEMES.keys()
    assert THEMES["perlado-claro"]["light"]
    assert not THEMES["perlado-oscuro"]["light"]


def test_legacy_theme_ids_are_kept():
    assert LEGACY_IDS <= THEMES.keys()


def test_only_perlado_themes_use_the_gradient():
    assert {name for name, theme in THEMES.items() if theme.get("backdrop")} == {
        "perlado-claro", "perlado-oscuro",
    }


def test_unknown_theme_falls_back_to_default():
    assert get_theme("no-existe")["id"] == DEFAULT_THEME
    assert get_theme(None)["id"] == DEFAULT_THEME


@pytest.mark.parametrize("theme", THEMES.values(), ids=list(THEMES))
def test_contrast_minimums(theme):
    chrome = _content_backgrounds(theme) | {theme["rail"], theme["side"]}
    for bg in chrome:
        assert contrast(theme["text"], bg) >= 7
        assert contrast(theme["muted"], bg) >= 4.5
        assert contrast(theme["dim"], bg) >= 3.0
        assert contrast(theme["accentText"], bg) >= 4.5
        assert contrast(theme["warn"], bg) >= 4.5
    assert contrast(theme["onAccent"], theme["accent"]) >= 4.5
    assert contrast(theme["onDanger"], theme["danger"]) >= 4.5


@pytest.mark.parametrize("theme", THEMES.values(), ids=list(THEMES))
def test_every_category_has_readable_colors(theme):
    assert set(theme["cats"]) == set(CATEGORIES)
    backgrounds = _content_backgrounds(theme)
    if theme.get("backdrop"):
        for bg in backgrounds:
            assert contrast(theme["free"], bg) >= 3.0
    for cat in CATEGORIES:
        for bg in backgrounds:
            assert contrast(theme["cats"][cat], bg) >= 3.0
        tag = theme["tags"][cat]
        assert contrast(tag["fg"], tag["bg"]) >= 4.5
