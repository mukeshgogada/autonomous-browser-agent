"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
SCREENSHOT_DIR = BASE_DIR / "screenshots"
EXPORT_DIR = BASE_DIR / "exports"


def resolve_database_path() -> Path:
    """Choose a SQLite path that avoids OneDrive file-locking issues."""

    configured_path = os.getenv("DATABASE_PATH")
    if configured_path:
        return Path(configured_path).expanduser()

    if "OneDrive" in BASE_DIR.parts:
        temp_data = Path(tempfile.gettempdir())
        return temp_data / "AutonomousBrowserAgent" / "agent.db"

    return DATA_DIR / "agent.db"


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the autonomous browser agent."""

    database_path: Path = field(default_factory=resolve_database_path)
    screenshot_dir: Path = SCREENSHOT_DIR
    export_dir: Path = EXPORT_DIR
    llm_provider: str = os.getenv("LLM_PROVIDER", "openai").lower()
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o")
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-1.5-pro")
    browser_headless: bool = os.getenv("BROWSER_HEADLESS", "false").lower() == "true"
    browser_timeout_ms: int = int(os.getenv("BROWSER_TIMEOUT_MS", "30000"))
    max_steps: int = int(os.getenv("MAX_AGENT_STEPS", "12"))
    retry_attempts: int = int(os.getenv("RETRY_ATTEMPTS", "2"))


def get_settings() -> Settings:
    """Create required folders and return immutable settings."""

    settings = Settings()
    DATA_DIR.mkdir(exist_ok=True)
    SCREENSHOT_DIR.mkdir(exist_ok=True)
    EXPORT_DIR.mkdir(exist_ok=True)
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    return settings
