"""Home v3 «Розмова + граф пам'яті» without a browser: cards, cases, captions, the case
chronology, the branch layout, contrast and the component sources."""

import math
from pathlib import Path
import re

import pytest

from app import palette
from app.core.database import ensure_schema
from app.i18n import UK
from app.memory import home_view as hv
from app.memory.ids import new_id
from app.memory.map.reader import HypothesisDecision, IncidentSummary, MemoryReader
from app.memory.models import Hypothesis, Knowledge
from app.ui import frame, headline, home_graph, home_style
from app.ui.home_graph import layout, scene
from app.ui.vitals import Vitals

from map_helpers import build_demo

from conftest import BOTH_DB_MODES

pytestmark = BOTH_DB_MODES

TEXT_RATIO, LINE_RATIO = 4.5, 3.0
DAY = "2026-12-08T12:00:00+00:00"


def decision(status="testing", statement="CPU load is caused by yes", incident=None,
             actor="rule", at=DAY, updated=DAY):
    hypothesis = Hypothesis(id=new_id("hypothesis"), incident_id=incident or new_id("incident"),
                            statement=statement, origin="user", status=status,
                            created_at=DAY, updated_at=updated)
    return HypothesisDecision(hypothesis, "Case", "investigating", actor, at)


def summary(status="open", created=DAY, ident=None):
    return IncidentSummary(id=ident or new_id("incident"), title="Disk full", status=status,
                           created_at=created, symptom="slow")


# --- cards -------------------------------------------------------------------------------------

@pytest.mark.parametrize("status, style, mark", [
    ("supported", "supported", "✓"), ("testing", "testing", "?"), ("refuted", "refuted", "✗"),
    ("proposed", "neutral", ""), ("inconclusive", "neutral", "?")])
def test_card_style_follows_the_status(status, style, mark):
    card, = hv.graph_cards([decision(status)])
    assert (card.style, card.mark, card.kind) == (style, mark, "hypothesis")


def test_knowledge_is_dark_glass_and_failed_knowledge_is_left_out():
    good = Knowledge(id=new_id("knowledge"), kind="root_cause_pattern", statement="Yes loads CPU",
                     status="verified", created_at=DAY, updated_at=DAY, times_confirmed=2)
    old = Knowledge(id=new_id("knowledge"), kind="root_cause_pattern", statement="Old idea",
                    status="deprecated", created_at=DAY, updated_at=DAY)
    cards = hv.graph_cards([], [good, old])
    assert [(card.style, card.caption) for card in cards] == [
        ("knowledge", "знання · підтверджено 2 рази")]


def test_testing_comes_first_and_at_most_six_cards():
    items = [decision("supported", f"Supported idea {i}", updated=f"2026-12-0{i + 1}T10:00:00+00:00")
             for i in range(5)] + [decision("refuted", "Refuted idea"),
                                   decision("testing", "Tested idea", updated=DAY)]
    cards = hv.graph_cards(items)
    assert len(cards) == hv.MAX_CARDS == 6
    assert cards[0].statement == "Tested idea"
    assert [card.status for card in cards[1:]] == ["supported"] * 5  # refuted drops out
    assert cards[1].statement == "Supported idea 4"  # newest first within a status


def test_the_same_statement_of_two_cases_is_one_card_that_opens_the_newest_case():
    old = decision("supported", "CPU load is caused by yes", updated="2026-12-07T10:00:00+00:00")
    new = decision("supported", "CPU  load is caused by YES", updated=DAY)
    card, = hv.graph_cards([old, new])
    assert card.count_text == "×2 · 2 інциденти"
    assert card.incident_id == new.hypothesis.incident_id
    assert set(card.incident_ids) == {old.hypothesis.incident_id, new.hypothesis.incident_id}


def test_empty_memory_gives_hints_instead_of_cards():
    data = scene.state([], alert=False, strip=[])
    assert data["cards"] == [] and data["hints"] == [UK(key) for key in hv.EMPTY_HINTS]
    assert len(data["hints"]) == 3
    with_card = scene.state(hv.graph_cards([decision()]), alert=False, strip=[])
    assert with_card["hints"] == []


def test_an_open_case_selects_its_card_and_dims_the_others():
    mine = decision("refuted", "Mine")
    other = decision("supported", "Other")
    cards = hv.graph_cards([mine, other], open_case=mine.hypothesis.incident_id)
    by = {card.statement: card for card in cards}
    assert by["Mine"].selected and not by["Mine"].dimmed
    assert by["Other"].dimmed and not by["Other"].selected
    data = scene.state(cards, alert=False, strip=[])
    branches = {card["statement"]: card["branch"] for card in data["cards"]}
    assert branches == {"Mine": "gold", "Other": "plain"}
    plain = scene.state(hv.graph_cards([mine, other]), alert=False, strip=[])
    assert {c["statement"]: c["branch"] for c in plain["cards"]} == {"Mine": "faint",
                                                                     "Other": "plain"}


@pytest.mark.parametrize("status, actor, caption", [
    ("supported", "rule", "підтвердило правило · 8 грудня"),
    ("refuted", "user", "ви спростували · 8 грудня"),
    ("testing", "rule", "перевіряється з 8 грудня"),
    ("supported", "user", "ви підтвердили · 8 грудня"),
])
def test_who_and_when_in_plain_words(status, actor, caption):
    assert hv.decision_caption(status, actor, DAY) == caption


# --- cases -------------------------------------------------------------------------------------

def test_the_case_counter_counts_open_and_investigating_only():
    tested = summary("investigating", "2026-12-08T13:00:00+00:00")
    items = [summary("open"), tested, summary("resolved"), summary("unresolved")]
    cases = hv.open_cases(items, [decision("testing", incident=tested.id)])
    assert len(cases) == 2
    assert cases[0].id == tested.id and cases[0].testing  # newest first, gold frame
    assert not cases[1].testing and cases[1].status_text == "відкритий"


@pytest.fixture
def demo(monkeypatch):
    ensure_schema()
    return build_demo(monkeypatch)


def test_case_chronology_with_the_evidence_line(demo):
    ids = demo
    records = MemoryReader().incident_records(ids["incident"])
    entries = hv.case_timeline(records)
    kinds = [entry.kind for entry in entries]
    assert kinds.count("observation") == 6 and kinds.count("hypothesis") == 2
    assert kinds.index("check") < kinds.index("result") < kinds.index("evidence")
    moments = [hv._moment(entry.at) for entry in entries]
    assert moments == sorted(moments)
    evidence = next(entry for entry in entries if entry.kind == "evidence")
    line = hv.evidence_line(evidence)
    assert line.startswith("доказ · list_top_processes: ")
    assert "підтримує гіпотезу «CPU load is caused by yes processes»" in line
    assert "спростовує гіпотезу «CPU load is caused by Ollama inference»" in line


def test_hypothesis_decisions_come_from_the_journal(demo):
    ids = demo
    decisions = {item.hypothesis.id: item for item in MemoryReader().hypothesis_decisions()}
    assert decisions[ids["yes"]].hypothesis.status == "supported"
    assert decisions[ids["yes"]].decided_by == "rule"  # the memory rules set the status
    cards = hv.graph_cards(list(decisions.values()))
    assert {card.caption.split(" · ")[0] for card in cards} == {"підтвердило правило",
                                                                 "спростувало правило"}


# --- the graph layout --------------------------------------------------------------------------

def _segments(points):
    return list(zip(points, points[1:]))


def _crosses(a, b, polygon) -> bool:
    """Does the segment a-b enter the (convex) polygon's interior?"""
    for k in range(41):
        t = k / 40
        x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        if _inside((x, y), polygon, margin=1.5):
            return True
    return False


def _inside(point, polygon, margin=0.0) -> bool:
    sign = None
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        cross = (x2 - x1) * (point[1] - y1) - (y2 - y1) * (point[0] - x1)
        distance = cross / math.hypot(x2 - x1, y2 - y1)
        if abs(distance) < margin:
            return False
        side = distance > 0
        if sign is None:
            sign = side
        elif side != sign:
            return False
    return True


@pytest.mark.parametrize("count", range(1, 7))
def test_branches_never_cross_a_card_or_the_mark(count):
    keys = [f"card-{i}" for i in range(count)]
    places = layout.place(keys)
    cards = [layout.card_corners(place) for place in places]
    left, top, right, bottom = layout.mark_box()
    mark = [(left, top), (right, top), (right, bottom), (left, bottom)]
    for place in places:
        for a, b in _segments(place.points):
            assert a[0] == b[0] or a[1] == b[1] or math.isclose(a[1], b[1])  # orthogonal
            for card in cards:
                assert not _crosses(a, b, card), (count, place.side, a, b)
            assert not _crosses(a, b, mark)
        assert place.end == place.points[-1]
        assert place.path.startswith("M") and ("A" in place.path or len(place.points) == 2)
        assert abs(place.angle) in (2, 3, 4)


def test_branches_of_a_side_start_apart_and_cards_do_not_overlap():
    places = layout.place([f"k{i}" for i in range(6)])
    for side in ("left", "right"):
        mine = [p for p in places if p.side == side]
        assert len({p.points[0][1] for p in mine}) == len(mine)
        rows = sorted(p.y for p in mine)
        assert all(b - a >= layout.CARD_MAX_HEIGHT + 14 for a, b in zip(rows, rows[1:]))


def test_the_tilt_is_fixed_per_card():
    assert layout.angle_for("hyp_1") == layout.angle_for("hyp_1")
    assert layout.place(["a", "b"])[0].angle == layout.place(["a", "b"])[0].angle


# --- contrast ----------------------------------------------------------------------------------

def _text_on(fill: str, text_alpha: float = 1.0) -> float:
    return palette.contrast(palette.blend(palette.TEXT, text_alpha, fill), fill)


@pytest.mark.parametrize("style", list(scene.CARD_FILL))
def test_card_text_contrast(style):
    for fill in scene.CARD_FILL[style]:
        assert _text_on(fill) >= TEXT_RATIO
        assert _text_on(fill, scene.CAPTION_OPACITY) >= TEXT_RATIO          # who and when
        if style == "refuted":
            assert _text_on(fill, scene.REFUTED_TEXT_OPACITY) >= TEXT_RATIO
    # a dimmed card (another case is open): flat fill, every line still readable
    assert _text_on(scene.DIMMED_FILL, scene.DIM_TEXT_OPACITY * scene.CAPTION_OPACITY) >= TEXT_RATIO


def test_panel_and_strip_contrast():
    surface = home_style.PANEL_BG
    muted = palette.blend(palette.TEXT, home_style.MUTED, surface)
    assert palette.contrast(muted, surface) >= TEXT_RATIO
    assert palette.contrast(palette.TEXT, home_style.USER_BUBBLE) >= TEXT_RATIO
    assert palette.contrast(palette.GOLD, palette.SURFACE2) >= TEXT_RATIO  # the counter
    assert palette.contrast(palette.BG, palette.GOLD) >= TEXT_RATIO        # the send arrow
    assert palette.contrast(home_style.EVIDENCE_BAR, surface) >= LINE_RATIO
    for text in (palette.TEXT, palette.GOLD):                             # the strip values
        assert palette.contrast(text, palette.BG) >= TEXT_RATIO
    assert palette.contrast(palette.GOLD, palette.BG) >= LINE_RATIO       # the gold branch


# --- the component -----------------------------------------------------------------------------

def test_the_skeleton_does_not_depend_on_the_values():
    assert scene.skeleton() == scene.skeleton()
    html = scene.skeleton()
    assert html.count('class="hg-card"') == scene.SLOTS == 6
    assert html.count('class="hg-branch"') == 6 and html.count('class="hg-hint"') == 3
    assert 'class="outer"' in html  # the line that turns gold in the alert state


def test_no_external_urls_and_only_brand_colours():
    sources = home_graph.sources()
    texts = [*sources.values(), home_style.CSS, frame.CSS]
    for text in texts:
        cleaned = text.replace("http://www.w3.org/2000/svg", "")  # an XML namespace, not a fetch
        assert not re.search(r"https?://|url\(\s*['\"]?//|\bsrc=['\"]//", cleaned)
        assert "@import" not in cleaned and "@keyframes" not in cleaned
        assert set(re.findall(r"#[0-9A-F]{6}", text)) <= set(palette.BRAND)
        for red, green, blue in re.findall(r"rgba\((\d+),(\d+),(\d+),", text):
            assert f"#{int(red):02X}{int(green):02X}{int(blue):02X}" in palette.BRAND
    js = sources["js"]
    assert "requestAnimationFrame" not in js and "fetch(" not in js and "innerHTML" not in js
    for signal in ('"visibilitychange"', '"juli-window"', "prefers-reduced-motion"):
        assert signal in js


def test_state_carries_the_alert_and_reduced_motion():
    data = scene.state([], alert=True, strip=[], reduce=True)
    assert data["alert"] is True and data["reduce"] is True and data["fps"] <= 8


def test_strip_values_are_gold_above_the_threshold_and_unknown_is_a_dash():
    vitals = Vitals({"cpu": 95.0, "memory": 40.0, "disk": None, "network": 3.0},
                    {"cpu": "95 %", "memory": "40 %", "disk": "—", "network": "1,2"},
                    {"network": "КБ/с"}, "fresh", 1.0)
    items = {item["name"]: item for item in scene.strip_items(
        vitals, {"cpu_usage": 90.0, "memory_usage": 90.0, "disk_usage": 90.0})}
    assert items["cpu"]["hot"] and not items["memory"]["hot"]
    assert items["disk"]["text"] == "—" and not items["disk"]["hot"]
    assert items["network"]["text"] == "1,2 КБ/с" and not items["network"]["hot"]


def test_watch_line():
    fresh = {"freshness": {"state": "fresh", "latest_snapshot_age_seconds": 18.2}}
    assert headline.watch_line(fresh) == ("Стежу за системою · 18 с тому", True)
    assert headline.watch_line({"freshness": {"state": "fresh",
                                              "latest_snapshot_age_seconds": 300}}) == (
        "Стежу за системою · 5 хв тому", True)
    text, live = headline.watch_line(None)
    assert not live and text == "Ще немає даних моніторингу"


# --- one refresh for the page, none while hidden ------------------------------------------------

def test_the_home_page_has_one_refresh_driven_by_the_graph():
    from pathlib import Path
    home = (Path(__file__).resolve().parent.parent / "app" / "views" / "home.py").read_text()
    assert "run_every=" not in home  # no timers of its own: the graph asks for data
    router = (Path(__file__).resolve().parent.parent / "app" / "dashboard.py").read_text()
    assert 'live_logo=key != "home"' in router  # the header logo has no own timer on home
    js = home_graph.sources()["js"]
    assert 'graph.trigger("tick"' in js
    assert "graph.hidden" in js and "graph.missed" in js  # no refresh while hidden, one on return


def test_the_refresh_also_sets_the_header_logo_and_the_status_line():
    logo = {"src": frame.logo_uri(True), "title": frame.logo_title(True)}
    data = scene.state([], alert=True, strip=[], logo=logo,
                       watch={"text": "Стежу за системою · 4 с тому", "fresh": True})
    assert data["logo"]["title"] == "JULI: є активна аномалія"
    assert data["logo"]["src"] == frame.logo_uri(True) != frame.logo_uri(False)
    assert data["watch"] == {"text": "Стежу за системою · 4 с тому", "fresh": True}
    assert data["refresh"] == scene.REFRESH_SECONDS == 10
    assert 'img.juli-logo' in home_graph.sources()["js"]
    assert 'class="juli-logo"' in frame.brand_html(False)


def test_text_is_at_least_13_px_and_the_base_is_17():
    from app.ui.iso import scene as iso_scene
    texts = [home_graph.sources()["css"], home_style.CSS, frame.CSS, iso_scene.css()
             if hasattr(iso_scene, "css") else ""]
    sizes = [float(size) for text in texts
             for size in re.findall(r"font(?:-size)?: (?:\d+ )?(\d+(?:\.\d+)?)px", text)]
    sizes += [float(size) for size in re.findall(r"clamp\((\d+(?:\.\d+)?)px", texts[0])]
    assert sizes and min(sizes) >= 13
    config = (Path(__file__).resolve().parent.parent / ".streamlit" / "config.toml").read_text()
    assert re.search(r"^baseFontSize = 17\b", config, re.M)
