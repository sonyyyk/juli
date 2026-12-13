"""``main.py memory graph`` (Memory Map export, D7)."""

import shutil

import pytest

import main
from app.memory import map_cli

from map_helpers import build_demo, memory_rows

from conftest import BOTH_DB_MODES

pytestmark = BOTH_DB_MODES


@pytest.fixture
def demo(memory_db, monkeypatch):
    return build_demo(monkeypatch)


def run(capsys, *argv):
    code = main.main(["memory", "graph", *argv])
    out, err = capsys.readouterr()
    return code, out, err


def test_dot_export_by_prefix(demo, tmp_path, capsys):
    out = tmp_path / "graph.dot"

    code, stdout, _ = run(capsys, demo["incident"][4:12], "--out", str(out))

    assert code == 0 and f"Wrote {out}" in stdout and "step 22 of 22" in stdout
    text = out.read_text(encoding="utf-8")
    assert text.startswith("digraph JULI_memory {") and 'shape="hexagon"' in text


def test_step_and_language(demo, tmp_path, capsys):
    out = tmp_path / "step.dot"

    code, stdout, _ = run(capsys, demo["incident"], "--out", str(out), "--step", "3",
                          "--lang", "en")

    assert code == 0 and "step 3 of 22" in stdout
    text = out.read_text(encoding="utf-8")
    assert "Incident" in text and "step 3 of 22" in text and "Інцидент" not in text


@pytest.mark.skipif(shutil.which("dot") is None, reason="Graphviz 'dot' is not installed")
@pytest.mark.parametrize("suffix, magic", [(".svg", b"<?xml"), (".png", b"\x89PNG")])
def test_svg_and_png_are_rendered_by_graphviz(demo, tmp_path, capsys, suffix, magic):
    out = tmp_path / f"graph{suffix}"

    code, _, err = run(capsys, demo["incident"], "--out", str(out))

    assert code == 0, err
    assert out.read_bytes().startswith(magic)


def test_missing_graphviz_is_a_clear_error(demo, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(map_cli.shutil, "which", lambda name: None)

    code, _, err = run(capsys, demo["incident"], "--out", str(tmp_path / "g.svg"))

    assert code == 1 and "sudo apt install graphviz" in err and "Traceback" not in err
    assert not (tmp_path / "g.svg").exists()


@pytest.mark.parametrize("argv", [["--out", "graph.pdf"], ["--out", "g.dot", "--step", "-1"],
                                  ["--lang", "de", "--out", "g.dot"], []])
def test_bad_arguments_exit_2(demo, capsys, argv):
    with pytest.raises(SystemExit) as exit_info:
        main.main(["memory", "graph", demo["incident"], *argv])
    assert exit_info.value.code == 2


def test_unknown_incident_returns_1(demo, tmp_path, capsys):
    code, _, err = run(capsys, "inc_ffffffff", "--out", str(tmp_path / "g.dot"))
    assert code == 1 and "no incident matches" in err


def test_export_is_read_only_and_never_creates_the_database(demo, tmp_path, capsys,
                                                             monkeypatch):
    before = memory_rows()
    run(capsys, demo["incident"], "--out", str(tmp_path / "g.dot"))
    assert memory_rows() == before

    missing = tmp_path / "none.db"
    monkeypatch.setenv("JULI_DB_PATH", str(missing))
    code, _, err = run(capsys, "inc_12345678", "--out", str(tmp_path / "x.dot"))
    assert code == 1 and "does not exist" in err
    assert not missing.exists()


def test_memory_commands_do_not_touch_the_llm(demo, tmp_path, capsys, monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError("memory commands must not use the LLM or AgentCore")

    monkeypatch.setattr(main, "AgentCore", explode)
    monkeypatch.setattr(main, "OllamaProvider", explode)
    assert run(capsys, demo["incident"], "--out", str(tmp_path / "g.dot"))[0] == 0
