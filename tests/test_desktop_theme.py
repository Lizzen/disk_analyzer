import pytest

from desktop.theme import (
    CATEGORIES, DEFAULT_THEME, THEMES, contrast, get_theme,
)

LEGACY_IDS = {
    "dark-void", "midnight-blue", "forest", "light", "logo-neon", "logo-pastel",
    "dark-premium", "dracula", "nord", "tokyo-night", "catppuccin-mocha",
    "github-dark", "logo-crystal", "logo-dusk", "logo-mist",
}


def test_default_and_new_themes_exist():
    assert DEFAULT_THEME == "grafito"
    assert {"grafito", "negro"} <= THEMES.keys()


def test_legacy_theme_ids_are_kept():
    assert LEGACY_IDS <= THEMES.keys()


def test_unknown_theme_falls_back_to_default():
    assert get_theme("no-existe")["id"] == DEFAULT_THEME
    assert get_theme(None)["id"] == DEFAULT_THEME


@pytest.mark.parametrize("theme", THEMES.values(), ids=list(THEMES))
def test_contrast_minimums(theme):
    chrome = (theme["bg"], theme["rail"], theme["side"])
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
    for cat in CATEGORIES:
        assert contrast(theme["cats"][cat], theme["bg"]) >= 3.0
        tag = theme["tags"][cat]
        assert contrast(tag["fg"], tag["bg"]) >= 4.5
