"""Safe defaults in .streamlit/config.toml for any dashboard launch."""

from pathlib import Path
import tomllib

CONFIG = Path(__file__).resolve().parent.parent / ".streamlit" / "config.toml"


def test_dashboard_listens_on_localhost_only():
    assert tomllib.loads(CONFIG.read_text())["server"]["address"] == "127.0.0.1"


def test_dashboard_sends_no_usage_statistics():
    assert tomllib.loads(CONFIG.read_text())["browser"]["gatherUsageStats"] is False
