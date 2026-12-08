"""The JULI palette (UI brief 2): only the eight brief colours, contrast of every
text / background pair in use, and the Streamlit theme kept equal to ``app/palette.py``."""

from pathlib import Path
import re
import tomllib

import pytest

from app import palette
from app import streamlit_style
from app.memory.map import style as graph_style
from app.ui import frame

PROJECT = Path(__file__).resolve().parent.parent
TEXT, LINE = 4.5, 3.0  # WCAG 2.1: text, graphical objects
BRIEF = {"#280003", "#2D1513", "#322A23", "#3B5443", "#89977A", "#D7D9B1", "#D1D49B", "#CACF85"}


def _theme() -> dict:
    return tomllib.loads((PROJECT / ".streamlit" / "config.toml").read_text())


def test_contrast_function():
    assert palette.contrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert palette.contrast("#FFFFFF", "#FFFFFF") == pytest.approx(1.0)
    assert palette.contrast(palette.SIDEBAR_TEXT, palette.SIDEBAR) == pytest.approx(5.70, abs=0.01)


def test_only_brief_colours():
    assert set(palette.BRIEF) == BRIEF
    colours = {value for name, value in vars(palette).items()
               if name.isupper() and isinstance(value, str) and value.startswith("#")}
    # white paper of exported figures, and the two derived colours of the monitoring page
    assert colours - BRIEF == {palette.PAPER, *palette.DERIVED}
    for text in ((PROJECT / ".streamlit" / "config.toml").read_text(),
                 streamlit_style.CSS, frame.CSS):
        assert set(re.findall(r"#[0-9A-F]{6}", text)) <= BRIEF
        # translucent colours too: rgba() of one of the eight (e.g. the canvas glow)
        for red, green, blue in re.findall(r"rgba\((\d+),(\d+),(\d+),", text):
            assert f"#{int(red):02X}{int(green):02X}{int(blue):02X}" in BRIEF


def test_brief_roles():
    assert (palette.SIDEBAR, palette.SIDEBAR_TEXT) == ("#3B5443", "#D7D9B1")
    assert (palette.ACTIVE, palette.ACTIVE_TEXT) == ("#280003", "#CACF85")
    assert (palette.PAGE, palette.SOFT, palette.SECONDARY) == ("#D7D9B1", "#D1D49B", "#89977A")
    assert (palette.INK, palette.INK_SECONDARY, palette.ACCENT) == ("#2D1513", "#322A23",
                                                                    "#280003")
    assert (palette.SUPPORTED, palette.TESTING, palette.REFUTED) == ("#3B5443", "#CACF85",
                                                                     "#280003")
    assert (graph_style.SUPPORTS_LINE, graph_style.CONTRADICTS_LINE) == ("#3B5443", "#280003")


def test_three_actors_differ():
    colours = list(graph_style.ACTOR_COLOR.values())
    assert len(set(colours)) == 3
    assert graph_style.ACTOR_ITALIC  # the third actor is also set apart by style


@pytest.mark.parametrize("status", ["supported", "testing", "refuted", "proposed",
                                    "inconclusive"])
def test_text_on_hypothesis_fills(status):
    fill, border, ink, _ = palette.HYPOTHESIS_STYLE[status]
    assert palette.contrast(ink, fill) >= TEXT


@pytest.mark.parametrize("status", ["supported", "testing", "refuted"])
def test_status_marks_and_shapes(status):
    fill, border, _, mark = palette.HYPOTHESIS_STYLE[status]
    assert mark  # ✓ ? ✗ always next to the colour
    assert palette.contrast(border, palette.PAGE) >= LINE  # the node edge is visible


@pytest.mark.parametrize("background", [palette.PAPER, palette.PAGE])
def test_graph_words_and_lines_on_both_backgrounds(background):
    for text in (*graph_style.ACTOR_COLOR.values(), graph_style.SUPPORTS_TEXT,
                 graph_style.CONTRADICTS_TEXT, graph_style.MUTED_TEXT, graph_style.DARK,
                 *graph_style.STATUS_TEXT.values(), palette.ACCENT, palette.INK,
                 palette.INK_SECONDARY):
        assert palette.contrast(text, background) >= TEXT, text
    for line in (graph_style.SUPPORTS_LINE, graph_style.CONTRADICTS_LINE,
                 graph_style.RULE_LINE, graph_style.MUTED_LINE):
        assert palette.contrast(line, background) >= LINE, line


def test_words_inside_the_other_nodes():
    words = (palette.INK, *graph_style.ACTOR_COLOR.values(), *graph_style.STATUS_TEXT.values())
    for kind, fill in graph_style.FILL.items():
        for text in words:
            assert palette.contrast(text, fill) >= TEXT, (kind, text)


def test_menu_colours():
    assert palette.contrast(palette.SIDEBAR_TEXT, palette.SIDEBAR) >= TEXT
    assert palette.contrast(palette.ACTIVE_TEXT, palette.ACTIVE) >= TEXT
    assert palette.contrast(palette.SIDEBAR_TEXT, palette.SIDEBAR_FIELD) >= TEXT
    assert palette.contrast(palette.SIDEBAR_CONTROL, palette.SIDEBAR) >= LINE


def test_testing_lime_is_never_text_on_light_backgrounds():
    assert palette.contrast(palette.TESTING, palette.PAGE) < TEXT  # why the rule exists
    assert palette.TESTING not in graph_style.ACTOR_COLOR.values()
    assert palette.TESTING not in graph_style.STATUS_TEXT.values()


def test_living_bloom_roles():
    """UI spec v2: canvas FOREST, navigation WINE, JULI column BROWN, light text, LIME accent."""
    assert (palette.CANVAS, palette.NAV, palette.JULI_COLUMN) == ("#3B5443", "#280003", "#2D1513")
    assert (palette.TEXT, palette.LIVE) == ("#D7D9B1", "#CACF85")
    assert palette.CANVAS_GLOW == ("#D7D9B1", 0.06)  # instead of #46634f (not in the palette)
    assert set(palette.BLOOM.values()) <= BRIEF
    for place, background in (("canvas", palette.CANVAS), ("juli", palette.JULI_COLUMN),
                              ("nav", palette.NAV)):
        assert palette.contrast(palette.TEXT, background) >= TEXT, place
        muted = palette.blend(palette.TEXT, palette.MUTED_OPACITY[place], background)
        assert palette.contrast(muted, background) >= TEXT, place
    for background in (palette.CANVAS, palette.JULI_COLUMN):
        assert palette.contrast(palette.LIVE, background) >= TEXT
        assert palette.contrast(palette.FIELD_BORDER, background) >= LINE
    assert palette.contrast(palette.TEXT, palette.FIELD) >= TEXT
    bubble = palette.blend(palette.USER_BUBBLE[0], palette.USER_BUBBLE[1], palette.JULI_COLUMN)
    assert palette.contrast(palette.TEXT, bubble) >= TEXT


def test_streamlit_theme_matches_the_palette():
    theme = _theme()
    main, side = theme["theme"], theme["theme"]["sidebar"]
    assert main["base"] == "dark"
    assert (main["backgroundColor"], main["secondaryBackgroundColor"], main["textColor"]) == (
        palette.CANVAS, palette.FIELD, palette.TEXT)
    assert main["primaryColor"] == main["linkColor"] == palette.LIVE
    assert main["borderColor"] == palette.FIELD_BORDER and main["showWidgetBorder"] is True
    assert (main["dataframeHeaderBackgroundColor"], main["dataframeHeaderTextColor"]) == (
        palette.BROWN, palette.TEXT)
    assert main["chartCategoricalColors"] == palette.CHART
    assert (side["backgroundColor"], side["textColor"], side["primaryColor"],
            side["secondaryBackgroundColor"]) == (palette.JULI_COLUMN, palette.TEXT,
                                                  palette.LIVE, palette.FIELD)
    badges = {"green": "supported", "red": "refuted", "yellow": "testing"}
    for section in (main, side):
        for colour, status in badges.items():
            fill = palette.HYPOTHESIS_STYLE[status][0]
            assert section[f"{colour}BackgroundColor"] == section[f"{colour}Color"] == fill
            assert section[f"{colour}TextColor"] == palette.ON_STATUS[status]
        assert (section["blueBackgroundColor"], section["blueTextColor"]) == (
            palette.RESOLVED, palette.ON_RESOLVED)
        for colour in (*badges, "blue"):
            assert palette.contrast(section[f"{colour}TextColor"],
                                    section[f"{colour}BackgroundColor"]) >= TEXT, colour
        assert palette.contrast(section["textColor"], section["backgroundColor"]) >= TEXT
        assert palette.contrast(section["textColor"], section["secondaryBackgroundColor"]) >= TEXT
        assert palette.contrast(section["linkColor"], section["backgroundColor"]) >= TEXT
        assert palette.contrast(section["borderColor"], section["backgroundColor"]) >= LINE
    # primary buttons: dark text on the light LIME (streamlit_style.CSS)
    assert palette.contrast(palette.BROWN, main["primaryColor"]) >= TEXT


def test_status_cells_and_incident_labels():
    assert streamlit_style.status_cell_style("✗ refuted") == (
        f"background-color: {palette.REFUTED}; color: {palette.ON_STATUS['refuted']}; "
        "font-weight: 600")
    assert streamlit_style.status_cell_style("supported").startswith(
        f"background-color: {palette.SUPPORTED}")
    assert streamlit_style.status_cell_style("planned") == ""
    label = streamlit_style.incident_label_markdown("Disk *full* [x]", "08.12.2026",
                                                    "resolved", 1, 2, 3)
    assert label == ("Disk \\*full\\* \\[x\\] · 08.12.2026 · :blue-badge[resolved] · "
                     ":green-badge[✓1] :red-badge[✗2] :yellow-badge[?3]")
    assert ":blue-badge[" not in streamlit_style.incident_label_markdown("a", "d", "open",
                                                                         0, 0, 0)


def test_desktop_start_page_is_wine_with_a_large_icon():
    import base64
    from app.desktop import shell_webview
    html = shell_webview.LOADING_HTML
    animation = shell_webview.ANIMATED_ICON_PATH.read_bytes()
    assert base64.b64encode(animation).decode() in html  # the one-shot bloom, not the static icon
    assert f"background:{palette.WINE}" in html
    assert "data:image/svg+xml;base64," in html  # the icon as the logo
    assert f'width="{shell_webview.LOGO_SIZE}"' in html and shell_webview.LOGO_SIZE >= 256
    for text in (palette.LIME, palette.CREAM):
        assert f"color:{text}" in html
        assert palette.contrast(text, palette.WINE) >= TEXT


def test_dashboard_chart_lines_are_visible_and_distinct():
    # the chart is drawn on the light paper field (usage_chart configures the background)
    for colour in _theme()["theme"]["chartCategoricalColors"]:
        assert palette.contrast(colour, palette.PAPER_FIELD) >= LINE, colour
    styles = list(palette.CHART_SERIES.values())
    assert len({(colour, tuple(dash)) for colour, dash, _ in styles}) == 3
    # the two near-black hues (Disk, RAM) differ by the dash pattern
    assert palette.CHART_SERIES["RAM"][1] and not palette.CHART_SERIES["Disk"][1]


def test_usage_chart_uses_the_series_styles():
    import pandas as pd
    frame = pd.DataFrame({"timestamp": ["2026-12-08T10:00:00+00:00", "2026-12-08T10:00:10+00:00"],
                          "CPU": [1.0, 2.0], "RAM": [40.0, 41.0], "Disk": [55.0, 55.0]})
    spec = streamlit_style.usage_chart(frame).to_dict()
    encoding = spec["encoding"]
    assert encoding["color"]["scale"]["range"] == [c for c, _, _ in palette.CHART_SERIES.values()]
    assert encoding["strokeDash"]["scale"]["range"] == [d for _, d, _ in
                                                        palette.CHART_SERIES.values()]
    assert spec["config"]["background"] == palette.PAPER_FIELD


def test_borders_are_visible():
    for background in (palette.PAGE, palette.SOFT):
        assert palette.contrast(palette.BORDER, background) >= LINE
    assert palette.contrast(palette.SAGE, palette.PAGE) < LINE  # why SAGE is not the border


def test_frame_css_uses_the_roles():
    css = frame.CSS
    assert f"background: {palette.NAV}" in css and f"background: {palette.JULI_COLUMN}" in css
    assert palette.rgba(*palette.CANVAS_GLOW) in css and f"), {palette.CANVAS}" in css
    assert f"width: {frame.NAV_WIDTH}px" in css and f"width: {frame.JULI_WIDTH}px" in css
    assert (frame.NAV_WIDTH, frame.JULI_WIDTH) == (76, 420)
    assert "font-family: Unbounded" in css and "'IBM Plex Sans'" in css
    assert "text-transform: uppercase" not in css


def test_who_label_stays_readable_on_hypothesis_fills_and_llm_is_italic():
    from app.memory.map.dot import _who
    labels = graph_style.LABELS["uk"]
    fill, _, ink, _ = palette.HYPOTHESIS_STYLE["refuted"]
    assert palette.contrast(graph_style.ACTOR_COLOR["user"], fill) < TEXT  # wine on wine
    assert f'<font color="{ink}">' in _who(labels, "hypothesis", "user", on=fill, ink=ink)
    assert "<i>" in _who(labels, "link", "llm") and "<i>" not in _who(labels, "link", "user")


def test_icons_keep_the_design():
    static = (PROJECT / "assets" / "icons" / "juli.svg").read_text()
    animated = (PROJECT / "assets" / "icons" / "juli-anim.svg").read_text()
    assert static.count('opacity=".62"') == 5  # five petals, opacity is the design
    assert "to{opacity:.62}" in animated  # the bloom ends at the same opacity
    assert "infinite" not in animated  # plays once, the flower stays
    for svg in (static, animated):
        assert set(re.findall(r"#[0-9A-F]{6}", svg)) <= BRIEF
