"""The JULI palette (brand 09.12.2026): only the ten brand colours, contrast of every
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
BRAND = {"#0E0909", "#181110", "#221917", "#2E2622", "#3B5443", "#83A27D", "#CBEFB6", "#D0F0BD",
         "#F0C844", "#D9AC2A"}
DARK = ("#0E0909", "#181110", "#221917")  # bg, surface, surface2


def _theme() -> dict:
    return tomllib.loads((PROJECT / ".streamlit" / "config.toml").read_text())


def test_contrast_function():
    assert palette.contrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert palette.contrast("#FFFFFF", "#FFFFFF") == pytest.approx(1.0)
    assert palette.contrast(palette.TEXT, palette.BG) == pytest.approx(15.90, abs=0.01)


def test_only_brand_colours():
    assert set(palette.BRAND) == BRAND
    assert palette.DERIVED == ()
    colours = {value for name, value in vars(palette).items()
               if name.isupper() and isinstance(value, str) and value.startswith("#")}
    assert colours - BRAND == {palette.PAPER}  # white paper of exported figures
    for text in ((PROJECT / ".streamlit" / "config.toml").read_text(),
                 streamlit_style.CSS, frame.CSS):
        assert set(re.findall(r"#[0-9A-F]{6}", text)) <= BRAND
        # translucent colours too: rgba() of one of the ten (e.g. the canvas glow)
        for red, green, blue in re.findall(r"rgba\((\d+),(\d+),(\d+),", text):
            assert f"#{int(red):02X}{int(green):02X}{int(blue):02X}" in BRAND


def test_brand_roles():
    """Old role -> new colour (the table in docs/brand_report.md)."""
    assert (palette.CANVAS, palette.NAV, palette.JULI_COLUMN) == ("#0E0909", "#181110", "#221917")
    assert (palette.FIELD, palette.FIELD_BORDER) == ("#181110", "#83A27D")
    assert (palette.TEXT, palette.LIVE, palette.DEEP) == ("#D0F0BD", "#F0C844", "#0E0909")
    assert (palette.PAGE, palette.SOFT, palette.SECONDARY) == ("#D0F0BD", "#CBEFB6", "#83A27D")
    assert (palette.INK, palette.INK_SECONDARY, palette.ACCENT) == ("#0E0909", "#2E2622",
                                                                    "#3B5443")
    assert (palette.SUPPORTED, palette.TESTING, palette.REFUTED) == ("#3B5443", "#F0C844",
                                                                     "#2E2622")
    assert (palette.RESOLVED, palette.ON_RESOLVED) == ("#83A27D", "#0E0909")
    assert (palette.ISO_ACCENT, palette.ISO_LINE, palette.ISO_TEXT) == ("#F0C844", "#D0F0BD",
                                                                        "#D0F0BD")
    assert (graph_style.SUPPORTS_LINE, graph_style.CONTRADICTS_LINE) == ("#3B5443", "#0E0909")


def test_the_pairs_that_do_not_pass_are_kept_out_of_text_and_edges():
    """Why some brand colours have narrow roles (the palette's docstring)."""
    for background in DARK:
        assert palette.contrast(palette.BORDER, background) < LINE  # divider only
        assert palette.contrast(palette.GREEN_DEEP, background) < LINE  # fill only
        assert palette.contrast(palette.FIELD_BORDER, background) >= LINE
    for colour in (palette.SAGE, palette.GOLD_DEEP, palette.GOLD):
        assert palette.contrast(colour, palette.PAGE) < LINE  # never ink on the paper
    for name in ("FIELD_BORDER", "LIVE", "TEXT", "ISO_TEXT", "ISO_ACCENT"):
        assert getattr(palette, name) not in (palette.BORDER, palette.GREEN_DEEP), name
    assert palette.GOLD_DEEP not in vars(graph_style).values()


def test_text_on_every_dark_background():
    for background in DARK:
        for text in (palette.TEXT, palette.GOLD, palette.GREEN_LIGHT, palette.SAGE):
            assert palette.contrast(text, background) >= TEXT, (text, background)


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


def test_testing_gold_is_never_text_on_light_backgrounds():
    assert palette.contrast(palette.TESTING, palette.PAGE) < TEXT  # why the rule exists
    assert palette.TESTING not in graph_style.ACTOR_COLOR.values()
    assert palette.TESTING not in graph_style.STATUS_TEXT.values()


def test_dark_window_roles():
    """Canvas BG, navigation SURFACE, JULI column SURFACE2, light text, GOLD accent."""
    assert palette.CANVAS_GLOW == ("#D0F0BD", 0.04)
    for place, background in (("canvas", palette.CANVAS), ("juli", palette.JULI_COLUMN),
                              ("nav", palette.NAV)):
        assert palette.contrast(palette.TEXT, background) >= TEXT, place
        muted = palette.blend(palette.TEXT, palette.MUTED_OPACITY[place], background)
        assert palette.contrast(muted, background) >= TEXT, place
    for background in (palette.CANVAS, palette.JULI_COLUMN, palette.NAV):
        assert palette.contrast(palette.LIVE, background) >= TEXT
        assert palette.contrast(palette.FIELD_BORDER, background) >= LINE
    assert palette.contrast(palette.TEXT, palette.FIELD) >= TEXT
    assert palette.contrast(palette.FIELD_BORDER, palette.FIELD) >= LINE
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
        palette.SURFACE2, palette.TEXT)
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
    # primary buttons: dark text on the light GOLD (streamlit_style.CSS)
    assert f"color: {palette.BG} !important" in streamlit_style.CSS
    assert palette.contrast(palette.BG, main["primaryColor"]) >= TEXT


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


def test_desktop_start_page_is_bg_with_the_mark():
    from app.desktop import shell_webview
    html = shell_webview.LOADING_HTML
    assert f"background:{palette.BG}" in html and shell_webview.MARK_WIDTH >= 256
    assert set(re.findall(r"#[0-9A-F]{6}", html)) <= BRAND
    error = shell_webview.error_html(shell_webview.DashboardStartError("x", "log"))
    assert f"color:{palette.GOLD}" in error and f"color:{palette.TEXT}" in error
    for text in (palette.GOLD, palette.TEXT):
        assert palette.contrast(text, palette.BG) >= TEXT
    assert palette.contrast(palette.TEXT, palette.SURFACE2) >= TEXT  # the log


def test_dashboard_chart_lines_are_visible_and_distinct():
    # the chart is drawn on the light paper field (usage_chart configures the background)
    for colour in _theme()["theme"]["chartCategoricalColors"]:
        assert palette.contrast(colour, palette.PAPER_FIELD) >= LINE, colour
    styles = list(palette.CHART_SERIES.values())
    assert len({(colour, tuple(dash)) for colour, dash, _ in styles}) == 3
    # the two near-black hues (Disk BG, RAM BORDER) differ by the dash pattern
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


def test_lines_on_the_paper_are_visible():
    for background in (palette.PAGE, palette.SOFT, palette.PAPER):
        for line in (palette.STRUCTURE_LINE, palette.SUPPORTS_LINE, palette.CONTRADICTS_LINE):
            assert palette.contrast(line, background) >= LINE


def test_frame_css_uses_the_roles():
    css = frame.CSS
    assert f"background: {palette.BG}" in css and f"height: {frame.HEADER_HEIGHT}px" in css
    assert f"border-bottom-color: {palette.LIVE}" in css  # the active page
    assert "font-family: Unbounded" in css and "'IBM Plex Sans'" in css
    assert "text-transform: uppercase" not in css
    assert [title for _, title, _, _ in frame.NAV_ITEMS] == ["Головна", "Моніторинг", "Пам'ять"]


def test_who_label_stays_readable_on_hypothesis_fills_and_llm_is_italic():
    from app.memory.map.dot import _who
    labels = graph_style.LABELS["uk"]
    fill, _, ink, _ = palette.HYPOTHESIS_STYLE["refuted"]
    assert palette.contrast(graph_style.ACTOR_COLOR["user"], fill) < TEXT  # near-black on dark
    assert f'<font color="{ink}">' in _who(labels, "hypothesis", "user", on=fill, ink=ink)
    assert "<i>" in _who(labels, "link", "llm") and "<i>" not in _who(labels, "link", "user")


def test_the_icons_are_the_brand_mark():
    brand = PROJECT / "docs" / "design" / "brand"
    icons = PROJECT / "assets" / "icons"
    assert (icons / "juli.svg").read_bytes() == (brand / "juli-mark-dark.svg").read_bytes()
    assert (icons / "juli-alert.svg").read_bytes() == (brand / "juli-mark-alert.svg").read_bytes()
    assert not (icons / "juli-anim.svg").exists()  # the S4 flower is in docs/design/archive
    assert (PROJECT / "docs" / "design" / "archive" / "juli-s4.svg").exists()
    assert (icons / "juli-small.svg").read_bytes() == (brand / "juli-mark-small.svg").read_bytes()
    assert (icons / "juli-start-anim.html").read_bytes() == \
        (brand / "juli-start-anim.html").read_bytes()
    for path in [*brand.glob("juli-*"), *icons.glob("juli*.svg"), icons / "juli-start-anim.html"]:
        text = path.read_text().upper()
        assert "#F2D27A" not in text and "#E0B450" not in text, path  # honey gold since 12-09
    assert palette.GOLD == "#F0C844" and palette.GOLD_DEEP == "#D9AC2A"
    for name in ("juli-mark-dark", "juli-mark-light", "juli-mark-alert", "juli-mark-small"):
        svg = (brand / f"{name}.svg").read_text()
        assert set(re.findall(r"#[0-9A-F]{6}", svg)) <= BRAND
        assert "<rect" not in svg  # no background
    # the alert mark differs only by the golden outer line
    dark = (brand / "juli-mark-dark.svg").read_text().splitlines()
    alert = (brand / "juli-mark-alert.svg").read_text().splitlines()
    changed = [(a, b) for a, b in zip(dark, alert) if a != b]
    assert len(changed) == 1 and 'stroke="#F0C844"' in changed[0][1]


def test_the_small_mark_fits_its_view_box():
    """viewBox -6 16 256 240: the outer arc (bottom y = 170 + 76, stroke 15) stays inside."""
    svg = (PROJECT / "docs" / "design" / "brand" / "juli-mark-small.svg").read_text()
    assert 'viewBox="-6 16 256 240"' in svg and 'stroke-width="15"' in svg
    assert 170 + 76 + 15 / 2 <= 16 + 240
