"""
TREXY SELF - Main Configuration
All sensitive and changeable settings are loaded from environment / database.
"""

from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

# Project root
# config/ is one level below the project root.
BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Application settings loaded from .env and environment variables."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Project Info
    PROJECT_NAME: str = "سلف تیرکسی"
    VERSION: str = "1.0.0"
    DEBUG: bool = False

    # Telegram Bot (Management)
    BOT_TOKEN: str = Field(default="", description="Aiogram management bot token")

    # Telegram API (Userbot / Telethon)
    API_ID: int = Field(default=0, description="Telegram API ID from my.telegram.org")
    API_HASH: str = Field(default="", description="Telegram API Hash")

    # Security
    ADMIN_ID: int = Field(default=6336410978, description="Main admin Telegram user ID")

    # Mini App
    WEBAPP_URL: str = Field(default="", description="Mini App URL (https) shown as button")

    # Paths
    DATABASE_PATH: str = Field(default="database/trexy_self.db")
    SESSIONS_DIR: str = Field(default="sessions")
    LOGS_DIR: str = Field(default="logs")

    # Logging
    LOG_LEVEL: str = Field(default="INFO")

    # Runtime flags (can be changed at runtime via DB)
    USERBOT_ENABLED: bool = True

    @property
    def database_url(self) -> str:
        return str(BASE_DIR / self.DATABASE_PATH)

    @property
    def sessions_path(self) -> Path:
        path = BASE_DIR / self.SESSIONS_DIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def logs_path(self) -> Path:
        path = BASE_DIR / self.LOGS_DIR
        path.mkdir(parents=True, exist_ok=True)
        return path


# Global settings instance
settings = Settings()


def reload_settings() -> Settings:
    """Reload settings from environment (useful after admin changes)."""
    global settings
    settings = Settings()
    return settings
