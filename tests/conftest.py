import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import settings  # noqa: E402  (loads .env, if present)

# Remember the real key (if any) for the opt-in live tests, then hide it from
# every other test so they can never call the paid API by accident.
REAL_OPENAI_KEY = os.getenv("OPENAI_API_KEY", "")
REAL_ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "")


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Every test gets its own empty database/data folder and no API keys."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    for info in settings.API_KEYS:
        monkeypatch.delenv(info.env_name, raising=False)
    return tmp_path / "data"
