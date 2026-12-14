"""Fonts are local files (OFL) with Cyrillic, served by Streamlit; nothing from the internet."""

from pathlib import Path
import re
import struct
import tomllib

import pytest

from app.ui import frame

PROJECT = Path(__file__).resolve().parent.parent
FONTS = PROJECT / "app" / "static" / "fonts"
CYRILLIC = "ЖжЇїЄєІіҐґ'"  # Ukrainian letters and the apostrophe


def theme() -> dict:
    return tomllib.loads((PROJECT / ".streamlit" / "config.toml").read_text())


def test_font_faces_point_to_local_files():
    config = theme()
    assert config["server"]["enableStaticServing"] is True
    faces = config["theme"]["fontFaces"]
    assert {face["family"] for face in faces} == {"Unbounded", "IBM Plex Sans", "IBM Plex Mono"}
    for face in faces:
        assert face["url"].startswith("app/static/fonts/")
        assert (PROJECT / face["url"]).is_file(), face["url"]
    assert {face["weight"] for face in faces if face["family"] == "IBM Plex Sans"} == {400, 500}
    assert {face["weight"] for face in faces if face["family"] == "IBM Plex Mono"} == {400, 500}
    assert (config["theme"]["font"], config["theme"]["headingFont"]) == ("IBM Plex Sans",
                                                                          "Unbounded")


def test_licences_lie_next_to_the_fonts():
    for name in ("OFL-Unbounded.txt", "OFL-IBMPlexSans.txt", "OFL-IBMPlexMono.txt"):
        assert "SIL Open Font License" in (FONTS / name).read_text()


def test_nothing_is_loaded_from_the_internet():
    texts = [(PROJECT / ".streamlit" / "config.toml").read_text(), frame.CSS]
    for text in texts:
        assert not re.search(r"https?://|fonts\.googleapis|fonts\.gstatic|@import", text)


@pytest.mark.parametrize("name", ["Unbounded-Variable.ttf", "IBMPlexSans-Regular.ttf",
                                  "IBMPlexSans-Medium.ttf", "IBMPlexMono-Regular.ttf",
                                  "IBMPlexMono-Medium.ttf"])
def test_fonts_have_ukrainian_letters(name):
    covered = cmap_codepoints((FONTS / name).read_bytes())
    missing = [char for char in CYRILLIC if ord(char) not in covered]
    assert not missing, missing


def cmap_codepoints(data: bytes) -> set[int]:
    """Code points of a TrueType font (cmap formats 4 and 12; no font library needed)."""
    tables = struct.unpack(">H", data[4:6])[0]
    offset = None
    for index in range(tables):
        tag, _, start, _ = struct.unpack(">4sIII", data[12 + 16 * index: 28 + 16 * index])
        if tag == b"cmap":
            offset = start
    assert offset is not None, "no cmap table"
    count = struct.unpack(">H", data[offset + 2: offset + 4])[0]
    points: set[int] = set()
    for index in range(count):
        _, _, sub = struct.unpack(">HHI", data[offset + 4 + 8 * index: offset + 12 + 8 * index])
        base = offset + sub
        kind = struct.unpack(">H", data[base: base + 2])[0]
        if kind == 4:
            segments = struct.unpack(">H", data[base + 6: base + 8])[0] // 2
            ends = struct.unpack(f">{segments}H", data[base + 14: base + 14 + 2 * segments])
            starts_at = base + 16 + 2 * segments
            starts = struct.unpack(f">{segments}H", data[starts_at: starts_at + 2 * segments])
            for first, last in zip(starts, ends):
                if first != 0xFFFF:
                    points.update(range(first, last + 1))
        elif kind == 12:
            groups = struct.unpack(">I", data[base + 12: base + 16])[0]
            for group in range(groups):
                first, last, _ = struct.unpack(
                    ">III", data[base + 16 + 12 * group: base + 28 + 12 * group])
                points.update(range(first, last + 1))
    return points
