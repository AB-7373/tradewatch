import os
from pathlib import Path

HERE = Path(__file__).parent


def _local_secrets():
    """Read .streamlit/secrets.toml if it exists, so the command-line tools use
    the same API key as the dashboard. The file is git-ignored."""
    path = HERE / ".streamlit" / "secrets.toml"
    try:
        import tomllib
        with open(path, "rb") as f:
            return tomllib.load(f)
    except (ImportError, OSError, ValueError):
        return {}


_secrets = _local_secrets()


def _setting(name, default=""):
    return os.getenv(name) or str(_secrets.get(name, default))


BASE_URL = _setting("TYPESAFE_BASE_URL", "https://api.codiv.ai")
API_KEY = _setting("TYPESAFE_API_KEY")
MODEL = _setting("JEV_MODEL", "openjev-latest")

TICKER = "^NSEI"      # NIFTY 50 on Yahoo Finance
HORIZON = 3           # predict this many hourly bars ahead
FLAT_BAND = 0.001     # moves smaller than +/-0.1% count as "flat"
CLASSES = ("up", "down", "flat")

ANSWERS_FILE = str(HERE / "sample_data" / "jev_answers.json")   # saved OpenJev answers
STATE_FILE = "state.json"
