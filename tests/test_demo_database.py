"""The demo database of deploy/demo (a branch is tried on it before the merge)."""

import importlib.util
from pathlib import Path

from app.config import PROJECT_ROOT
from app.memory.repository import MemoryRepository

DEMO = PROJECT_ROOT / "deploy" / "demo"


def load():
    spec = importlib.util.spec_from_file_location("juli_demo_fill", DEMO / "fill.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fill_makes_one_incident_of_each_kind_once():
    module = load()
    assert module.fill() == 0
    repo = MemoryRepository()
    incidents = repo.list_incidents()
    assert [item.status for item in incidents] == ["resolved", "investigating", "open", "open"]
    assert len(repo.list_proposals(incidents[1].id, status="pending")) == 1
    assert module.fill() == 0 and len(repo.list_incidents()) == 4


def test_fill_refuses_a_data_folder(tmp_path, monkeypatch):
    path = tmp_path / "data" / "juli.db"
    monkeypatch.setenv("JULI_DB_PATH", str(path))
    assert load().fill() == 1 and not path.exists()


def test_the_window_script_never_uses_the_real_database():
    script = (DEMO / "window.sh").read_text()
    assert 'JULI_DB_PATH="$folder/juli.db" JULI_DB_ENCRYPTION=off' in script
    assert script.index("export JULI_DB_PATH") < script.index("fill.py") < script.index(
        "app.desktop")
    assert "rm " not in script
