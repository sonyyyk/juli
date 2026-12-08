"""The JULI palette (UI brief): contrast of every text / background pair in use,
and the Streamlit theme kept equal to ``app/palette.py``."""

from pathlib import Path
import tomllib

import pytest

from app import palette
from app import streamlit_style
from app.memory.map import style as graph_style

PROJECT = Path(__file__).resolve().parent.parent
TEXT, LINE = 4.5, 3.0  # WCAG 2.1: text, graphical objects


def test_contrast_function():
    assert palette.contrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert palette.contrast("#FFFFFF", "#FFFFFF") == pytest.approx(1.0)
    assert palette.contrast("#748067", "#F0F8EA") == pytest.approx(3.84, abs=0.01)


@pytest.mark.parametrize("status", ["supported", "testing", "refuted", "proposed",
                                    "inconclusive"])
def test_text_on_hypothesis_fills(status):
    fill, border, ink, _ = palette.HYPOTHESIS_STYLE[status]
    assert palette.contrast(ink, fill) >= TEXT


@pytest.mark.parametrize("background", ["#FFFFFF", palette.PAGE])
def test_graph_words_and_lines_on_both_backgrounds(background):
    for text in (*graph_style.ACTOR_COLOR.values(), graph_style.SUPPORTS_TEXT,
                 graph_style.CONTRADICTS_TEXT, graph_style.MUTED_TEXT, graph_style.DARK,
                 *graph_style.STATUS_TEXT.values(), palette.PRIMARY_TEXT, palette.INK):
        assert palette.contrast(text, background) >= TEXT, text
    for line in (graph_style.SUPPORTS_LINE, graph_style.CONTRADICTS_LINE,
                 graph_style.RULE_LINE, graph_style.MUTED_LINE):
        assert palette.contrast(line, background) >= LINE, line


def test_words_inside_the_other_nodes():
    words = (palette.INK, *graph_style.ACTOR_COLOR.values(), *graph_style.STATUS_TEXT.values())
    for kind, fill in graph_style.FILL.items():
        for text in words:
            assert palette.contrast(text, fill) >= TEXT, (kind, text)


def test_status_and_accent_on_the_dark_menu():
    for colour in (palette.SUPPORTED, palette.REFUTED, palette.TESTING, palette.PRIMARY,
                   palette.PAGE):
        assert palette.contrast(colour, palette.SIDEBAR) >= TEXT, colour
    assert palette.contrast(palette.SIDEBAR, palette.ACCENT) >= TEXT  # active menu item


def test_testing_yellow_is_never_text_on_light_backgrounds():
    assert palette.contrast(palette.TESTING, palette.PAGE) < TEXT  # why the rule exists
    assert palette.TESTING not in graph_style.ACTOR_COLOR.values()
    assert palette.TESTING not in graph_style.STATUS_TEXT.values()
    theme = tomllib.loads((PROJECT / ".streamlit" / "config.toml").read_text())
    assert theme["theme"]["yellowTextColor"] != palette.TESTING


def test_streamlit_theme_matches_the_palette():
    theme = tomllib.loads((PROJECT / ".streamlit" / "config.toml").read_text())
    main, side = theme["theme"], theme["theme"]["sidebar"]
    assert (main["backgroundColor"], main["secondaryBackgroundColor"], main["textColor"]) == (
        palette.PAGE, palette.SOFT, palette.INK)
    assert main["primaryColor"] == palette.PRIMARY_TEXT
    assert palette.contrast("#FFFFFF", main["primaryColor"]) >= TEXT  # button text
    assert (main["greenColor"], main["redColor"], main["yellowColor"]) == (
        palette.SUPPORTED, palette.REFUTED, palette.TESTING)
    assert (main["greenTextColor"], main["redTextColor"]) == (palette.SUPPORTED_TEXT,
                                                              palette.REFUTED_TEXT)
    assert main["blueColor"] == palette.PRIMARY  # "resolved"
    assert (side["backgroundColor"], side["textColor"], side["primaryColor"]) == (
        palette.SIDEBAR, palette.PAGE, palette.ACCENT)
    assert side["blueTextColor"] == palette.PRIMARY
    assert palette.contrast(side["textColor"], side["secondaryBackgroundColor"]) >= TEXT
    for key in ("greenTextColor", "redTextColor", "yellowTextColor", "blueTextColor"):
        assert palette.contrast(side[key], side["backgroundColor"]) >= TEXT, key
    for key in ("greenTextColor", "redTextColor", "yellowTextColor", "blueTextColor",
                "linkColor"):
        assert palette.contrast(main[key], main["backgroundColor"]) >= TEXT, key


def test_status_cells_and_incident_labels():
    assert streamlit_style.status_cell_style("✗ refuted") == (
        f"background-color: {palette.REFUTED}; color: {palette.ON_STATUS}; font-weight: 600")
    assert streamlit_style.status_cell_style("supported").startswith(
        f"background-color: {palette.SUPPORTED}")
    assert streamlit_style.status_cell_style("planned") == ""
    label = streamlit_style.incident_label_markdown("Disk *full* [x]", "08.12.2026",
                                                    "resolved", 1, 2, 3)
    assert label == ("Disk \\*full\\* \\[x\\] · 08.12.2026 · :blue[resolved] · :green[✓1] "
                     ":red[✗2] :yellow[?3]")
    assert ":blue[" not in streamlit_style.incident_label_markdown("a", "d", "open", 0, 0, 0)


def test_desktop_start_page_uses_the_gradient_and_a_readable_card():
    from app.desktop import shell_webview
    html = shell_webview.LOADING_HTML
    assert f"linear-gradient(135deg,{palette.SAGE_LIGHT},{palette.SAGE_DARK}) fixed" in html
    assert f"background:{palette.PAGE};color:{palette.INK}" in html
    assert "data:image/svg+xml;base64," in html  # the icon as the logo
    assert palette.contrast(palette.PRIMARY_TEXT, palette.PAGE) >= TEXT


def test_dashboard_chart_lines_are_visible_on_the_page():
    theme = tomllib.loads((PROJECT / ".streamlit" / "config.toml").read_text())
    for colour in theme["theme"]["chartCategoricalColors"]:
        assert palette.contrast(colour, palette.PAGE) >= LINE, colour


def test_headings_use_the_readable_primary():
    assert palette.PRIMARY_TEXT in streamlit_style.CSS
    assert palette.ACCENT in streamlit_style.CSS  # the active menu item
