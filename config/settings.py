"""Central place for configuration.

All secrets (API keys) come from environment variables, usually loaded from a
private `.env` file in the project root. Nothing in this module ever prints or
returns the actual value of a key to the dashboard - only whether it is set.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# The folder that contains config/, database/, dashboard/ ...
BASE_DIR = Path(__file__).resolve().parent.parent

# Load the .env file once when the app starts. Existing environment variables
# win over values in the file (useful for tests and servers).
load_dotenv(BASE_DIR / ".env", override=False)

# Video lengths the app supports (in seconds).
VIDEO_DURATIONS: tuple[int, ...] = (30, 60, 90)

# What kind of input the user typed. Used later to tailor research prompts.
INPUT_TYPES: tuple[str, ...] = ("Topic", "Headline", "News story", "Something I heard")

# Sub-folders created for every project to hold generated files.
PROJECT_SUBFOLDERS: tuple[str, ...] = ("research", "script", "audio", "video", "visuals")


@dataclass(frozen=True)
class ApiKeyInfo:
    env_name: str
    service: str
    needed_from_phase: int


# Every key the finished app will use. They are only *required* once the
# phase that uses them is built.
API_KEYS: tuple[ApiKeyInfo, ...] = (
    ApiKeyInfo("OPENAI_API_KEY", "OpenAI (research, fact-checking, scripts)", 2),
    ApiKeyInfo("ANTHROPIC_API_KEY", "Claude (backup if OpenAI fails)", 2),
    ApiKeyInfo("ELEVENLABS_API_KEY", "ElevenLabs (voiceover)", 4),
    ApiKeyInfo("CREATOMATE_API_KEY", "Creatomate (optional video rendering)", 5),
    ApiKeyInfo("YOUTUBE_CLIENT_SECRETS_FILE", "YouTube Shorts", 6),
    ApiKeyInfo("META_ACCESS_TOKEN", "Instagram & Facebook Reels", 6),
    ApiKeyInfo("TIKTOK_ACCESS_TOKEN", "TikTok", 6),
)


def openai_model() -> str:
    """OpenAI model used for research and fact-checking (change it in .env)."""
    return os.getenv("OPENAI_MODEL", "").strip() or "gpt-5.4-mini"


def claude_model() -> str:
    """Claude model used as the backup for research and fact-checking."""
    return os.getenv("CLAUDE_MODEL", "").strip() or "claude-opus-5-5"


# Research/fact-check providers, tried in this order. Each entry: (name, key).
AI_PROVIDERS: tuple[tuple[str, str], ...] = (
    ("OpenAI", "OPENAI_API_KEY"),
    ("Claude", "ANTHROPIC_API_KEY"),
)


def any_research_provider_configured() -> bool:
    return any(is_key_configured(key) for _, key in AI_PROVIDERS)


class MissingApiKeyError(RuntimeError):
    """Raised when a feature needs an API key that is not configured."""


def require_key(env_name: str) -> str:
    """Return the key's value for use in backend code, or raise a friendly error."""
    value = os.getenv(env_name, "").strip()
    if not value:
        raise MissingApiKeyError(
            f"{env_name} is not set. Add it to your .env file (or the environment) "
            "and restart the app."
        )
    return value


def data_dir() -> Path:
    """Folder where the database and generated files live (git-ignored)."""
    return Path(os.getenv("DATA_DIR", BASE_DIR / "data"))


def database_path() -> Path:
    return Path(os.getenv("DATABASE_PATH", data_dir() / "content_factory.db"))


def projects_dir() -> Path:
    return data_dir() / "projects"


def is_key_configured(env_name: str) -> bool:
    """True if the environment variable exists and is not blank."""
    return bool(os.getenv(env_name, "").strip())


def api_key_status() -> list[tuple[ApiKeyInfo, bool]]:
    """List of (key info, configured?) - safe to show in the UI."""
    return [(info, is_key_configured(info.env_name)) for info in API_KEYS]
