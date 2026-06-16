"""Application configuration loaded from environment / .env."""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # AI agent
    anthropic_api_key: str = ""
    ai_model: str = "claude-opus-4-8"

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
        return bool(self.anthropic_api_key.strip())


settings = Settings()
