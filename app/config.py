"""Application configuration loaded from environment / .env."""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # AI agent
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    # Channels
    channel_mode: str = "simulation"  # "simulation" | "live"

    # Business config
    institute_name: str = "NewCoaching Institute"
    nudge_after_hours: int = 24
    reengage_after_hours: int = 72

    # Database
    database_url: str = "sqlite:///./boti.db"

    @property
    def ai_enabled(self) -> bool:
        return bool(self.gemini_api_key.strip())


settings = Settings()
