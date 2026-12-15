"""The ring graph's SVG tree, its export and the page component (Memory page v2)."""

import re

import pytest

from app import palette
from app.memory.map import icons, rings, rings_scene
from app.memory.map.graph import build_graph
from app.memory.map.reader import MemoryReader
from app.tools import registry
from app.ui import memory_rings

from conftest import BOTH_DB_MODES
from map_helpers import build_demo


@pytest.fixture
def demo(memory_db, monkeypatch):
    ids = build_demo(monkeypatch)
    records = MemoryReader().incident_records(ids["incident"])
    return ids, records, build_graph(records)


def walk(node):
    yield node
    for child in node.get("children", []):
        yield from walk(child)


def nodes_of(tree) -> dict[str, dict]:
    return {item["attrs"]["data-node"]: item for item in walk(tree)
            if item["tag"] == "g" and "data-node" in item["attrs"]}


def texts(tree) -> list[str]:
    return [item["text"] for item in walk(tree) if item.get("text")]


def colours(tree) -> set[str]:
    found = set()
    for item in walk(tree):
        for key in ("fill", "stroke", "stop-color"):
            value = item["attrs"].get(key, "")
            if value.startswith("#"):
                found.add(value.upper())
    return found


@BOTH_DB_MODES
def test_tree_names_the_case_and_every_card_is_a_button(demo):
    ids, records, full = demo
    tree = rings_scene.scene(full, rings.layout(full))

    assert tree["attrs"]["role"] == "img"
    assert "CPU overloaded (run 2)" in tree["attrs"]["aria-label"]
    cards = nodes_of(tree)
    assert {ids["incident"], ids["yes"], ids["ollama"], ids["action"], ids["evidence"],
            "observations"} <= set(cards)
    for card in cards.values():
        assert card["attrs"]["role"] == "button" and card["attrs"]["tabindex"] == "0"
        assert card["attrs"]["aria-label"]
    words = texts(tree)
    assert "H1 · SUPPORTED" in words and "H2 · REFUTED" in words
    assert "A1 · ПЕРЕВІРКА" in words and "list_top_processes" in words
    assert "E1 · ДОКАЗ" in words and "СИМПТОМ" in words and "ПІДТРИМУЄ" in words
    assert "СУПЕРЕЧИТЬ" in words and "правило" in words


@BOTH_DB_MODES
def test_service_words_in_english(demo):
    _, _, full = demo
    words = texts(rings_scene.scene(full, rings.layout(full), lang="en"))
    assert "E1 · EVIDENCE" in words and "SYMPTOM" in words and "SUPPORTS" in words
    assert "СИМПТОМ" not in words
    # Record text is never translated.
    assert any("CPU load is caused by" in word for word in words)


@BOTH_DB_MODES
def test_the_cause_chain_is_drawn_gold_on_the_dark_theme(demo):
    ids, _, full = demo
    tree = rings_scene.scene(full, rings.layout(full))
    chain = [item for item in walk(tree) if item["tag"] == "path"
             and "chain" in item["attrs"].get("class", "")]
    assert len(chain) == 5
    assert all(item["attrs"]["stroke"] == palette.GOLD for item in chain)
    assert "chain" in nodes_of(tree)[ids["yes"]]["attrs"]["class"]
    assert "chain" not in nodes_of(tree)[ids["ollama"]]["attrs"]["class"]


@BOTH_DB_MODES
def test_selected_node_and_replay_highlight(demo):
    ids, records, full = demo
    tree = rings_scene.scene(full, rings.layout(full), selected=ids["yes"])
    assert "selected" in nodes_of(tree)[ids["yes"]]["attrs"]["class"]

    snapshot = build_graph(records, 9)
    event = snapshot.current_event
    tree = rings_scene.scene(snapshot, rings.layout(snapshot, full), highlight=event.entity_id)
    cards = nodes_of(tree)
    assert ids["evidence"] not in cards           # the future is not drawn
    current = [key for key, card in cards.items() if "current" in card["attrs"]["class"]]
    assert current == [rings.layout(snapshot, full).alias.get(event.entity_id, event.entity_id)]


@BOTH_DB_MODES
def test_filters_hide_node_types_and_link_classes(demo):
    ids, _, full = demo
    placed = rings.layout(full)
    tree = rings_scene.scene(full, placed, kinds=("observation", "action", "evidence"))
    assert ids["yes"] not in nodes_of(tree) and ids["incident"] in nodes_of(tree)

    tree = rings_scene.scene(full, placed, links="evidential")
    kinds = {item["attrs"]["d"] for item in walk(tree) if item["tag"] == "path"
             and "data-src" in item["attrs"]}
    assert len(kinds) == 2                        # supports and contradicts only
    tree = rings_scene.scene(full, placed, links="structural")
    assert "ПІДТРИМУЄ" not in texts(tree)


@BOTH_DB_MODES
def test_export_is_a_safe_standalone_svg(demo, monkeypatch):
    ids, records, full = demo
    full.nodes[[n.id for n in full.nodes].index(ids["yes"])].data["statement"] = (
        '<script>alert("x")</script> & more')
    for theme in ("dark", "paper"):
        text = rings_scene.to_svg(rings_scene.scene(full, rings.layout(full), theme=theme,
                                                    interactive=False, title=True))
        assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<svg ')
        assert "<script" not in text and "&lt;script&gt;" in text
        assert not re.search(r"https?://(?!www\.w3\.org/2000/svg)", text)
        assert 'role="button"' not in text
        assert "Пам'ять JULI: «CPU overloaded (run 2)»" in text


@BOTH_DB_MODES
def test_only_brand_colours_and_no_gold_on_the_paper(demo):
    _, _, full = demo
    placed = rings.layout(full)
    brand = {colour.upper() for colour in palette.BRAND} | {palette.PAPER}
    dark = rings_scene.scene(full, placed)
    paper = rings_scene.scene(full, placed, theme="paper", title=True)
    assert colours(dark) <= brand and colours(paper) <= brand
    assert palette.GOLD not in colours(paper)
    assert not any(item["tag"] in ("filter", "radialGradient") for item in walk(paper))
    assert paper["children"][0]["attrs"]["fill"] == palette.PAPER == "#FFFFFF"
    assert palette.PAPER_FIELD not in {item["attrs"].get("fill") for item in paper["children"]}


@BOTH_DB_MODES
def test_text_is_at_least_13_units(demo):
    _, _, full = demo
    tree = rings_scene.scene(full, rings.layout(full), title=True)
    sizes = [float(item["attrs"]["font-size"]) for item in walk(tree)
             if "font-size" in item["attrs"]]
    assert sizes and min(sizes) >= 13


def test_text_contrast_on_the_cards():
    for theme in ("dark", "paper"):
        colours_ = rings_scene.THEMES[theme]
        for kind in ("incident", "observation", "action", "evidence", "more"):
            fill, _, text = colours_[kind]
            assert palette.contrast(text, fill) >= 4.5, (theme, kind)
        for status, (fill, _, text, head) in colours_["hypothesis"].items():
            assert palette.contrast(text, fill) >= 4.5, (theme, status)
            assert palette.contrast(head, fill) >= 4.5, (theme, status)


def test_wrap_and_fit():
    assert rings_scene._fit("short", 200, 0.6) == "short"
    assert rings_scene._fit("x" * 80, 100, 0.6).endswith("…")
    lines = rings_scene._wrap("one two three four five six seven eight nine ten eleven",
                              100, 0.56, 2)
    assert len(lines) == 2 and lines[-1].endswith("…")


# --- the component ----------------------------------------------------------------------------

def test_component_sources_load_nothing_and_never_write_markup():
    sources = memory_rings.sources()
    for text in sources.values():
        cleaned = text.replace("http://www.w3.org/2000/svg", "")
        assert not re.search(r"https?://|@import|url\(", cleaned)
    js = sources["js"]
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "fetch(", "XMLHttpRequest",
                   "eval(", "setInterval", "setTimeout", "requestAnimationFrame"):
        assert banned not in js, banned
    assert "createElementNS" in js and "textContent" in js and '"select"' in js


def test_component_css_is_at_least_13_px_and_brand_only():
    css = memory_rings.css()
    sizes = [float(value) for value in re.findall(r"font-size:\s*([\d.]+)px", css)]
    assert all(size >= 13 for size in sizes)
    for colour in re.findall(r"#[0-9A-Fa-f]{6}", css):
        assert colour.upper() in {item.upper() for item in palette.BRAND}


@BOTH_DB_MODES
def test_state_key_follows_the_tree(demo):
    _, _, full = demo
    placed = rings.layout(full)
    one = memory_rings.state(rings_scene.scene(full, placed))
    two = memory_rings.state(rings_scene.scene(full, placed))
    three = memory_rings.state(rings_scene.scene(full, placed, lang="en"))
    assert one["key"] == two["key"] != three["key"]


def test_page_css_sizes_colours_and_contrast():
    from app.ui import memory_style

    css = memory_style.CSS
    sizes = [float(value) for value in re.findall(r"font-size:\s*([\d.]+)px", css)]
    assert sizes and min(sizes) >= 13
    for colour in re.findall(r"#[0-9A-Fa-f]{6}", css):
        assert colour.upper() in {item.upper() for item in palette.BRAND}
    assert not re.search(r"https?://|@import|url\(", css)
    # Text pairs of the page: muted captions, headings, the gold badge, list entries.
    for text, background in ((palette.SAGE, palette.SURFACE), (palette.SAGE, palette.BG),
                             (palette.GREEN_LIGHT, palette.SURFACE), (palette.BG, palette.GOLD),
                             (palette.TEXT, palette.GREEN_DEEP), (palette.GOLD, palette.SURFACE2),
                             (palette.GREEN_LIGHT, palette.GREEN_DEEP)):
        assert palette.contrast(text, background) >= 4.5, (text, background)


def test_page_html_escapes_record_text():
    from app.ui import memory_style

    evil = "<img src=x onerror=alert(1)>"
    out = memory_style.details({"head": evil, "text": evil, "rows": [(evil, evil)],
                                "links": [{"text": evil, "why": evil, "accent": False}]})
    out += memory_style.journal([{"what": evil, "who": evil, "why": evil, "accent": True}])
    out += memory_style.title(evil, evil, evil) + memory_style.chips([(evil, True)])
    assert "<img" not in out


# --- the cards: whole names, icons ------------------------------------------------------------

def test_every_tool_name_fits_its_card():
    width = rings.SIZE["action"][0] - 2 * rings_scene.PAD
    for name in registry.TOOL_REGISTRY:
        assert rings_scene._fit(name, width, rings_scene.MONO_WIDTH) == name


def test_the_card_shows_the_gist_of_the_evidence():
    width = rings.SIZE["evidence"][0] - 2 * rings_scene.PAD

    def lines(summary):
        return rings_scene._wrap(rings_scene.gist(summary), width, rings_scene.SANS_WIDTH,
                                 rings_scene.EVIDENCE_LINES)

    top = ("Top 5 of 493 processes by CPU over 1.0 s (100% = one core): yes (pid 4242) 100.9%, "
           "yes (pid 4243) 99.9%, yes (pid 4244) 99.8%, yes (pid 4245) 99.5%, "
           "yes (pid 4246) 99.0%")
    shown = " ".join(lines(top))
    assert shown.startswith("Top 5 CPU: yes 100.9%, yes 99.9%") and "pid" not in shown
    for whole in ("Disk usage 89.3% (25.31 GiB free of 233.18 GiB)",
                  "Memory usage 42.1% (13.00 GiB used of 31.00 GiB)",
                  "Process 4242 (yes): running, CPU 99.0% over 1.0 s, RSS 1.75 MiB",
                  "Network counters since boot over 5 interfaces: received 1234.5 MiB, "
                  "sent 123.4 MiB"):
        assert not any("…" in line for line in lines(whole)), whole
    assert rings_scene.gist("a note by the user") == "a note by the user"


@BOTH_DB_MODES
def test_status_marks_are_shapes_not_font_glyphs(demo):
    ids, _, full = demo
    for theme in ("dark", "paper"):
        tree = rings_scene.scene(full, rings.layout(full), theme=theme)
        cards = nodes_of(tree)
        for node_id, name in ((ids["yes"], "ri-check"), (ids["ollama"], "ri-cross")):
            assert any(name in item["attrs"].get("class", "") for item in walk(cards[node_id]))
        assert not re.search("[✓✗◐●]", rings_scene.to_svg(tree))


def test_icons_are_self_contained():
    import base64

    assert set(icons.OF_STATUS.values()) == set(icons.SHAPES)
    for name in icons.SHAPES:
        head, body = icons.uri(name, palette.GOLD).split(",", 1)
        assert head == "data:image/svg+xml;base64"
        text = base64.b64decode(body).decode()
        assert text.startswith("<svg ") and palette.GOLD in text and "{c}" not in text
