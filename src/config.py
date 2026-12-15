"""Application configuration (pydantic-settings).

All values come from environment variables / a local `.env` file; in
production they are provided by GitHub Secrets. Secret values are wrapped in
`SecretStr` so an accidental log/repr never leaks them.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    #: Telegram bot token from @BotFather.
    bot_token: SecretStr
    #: Redis connection URL, e.g. rediss://default:xxx@host.upstash.io:6379
    redis_url: SecretStr
    #: PostgreSQL connection URL, e.g. postgresql+asyncpg://user:pass@host/db
    database_url: SecretStr
    #: Optional comma-separated admin Telegram user ids ("123,456").
    admin_ids: list[int] = []
    #: Logging level: DEBUG / INFO / WARNING / ERROR.
    log_level: str = "INFO"
    #: Long-polling timeout for getUpdates, seconds.
    polling_timeout: int = 30

    @field_validator("admin_ids", mode="before")
    @classmethod
    def _parse_admin_ids(cls, value: Any) -> Any:
        """Accept both a comma-separated string and a JSON list."""
        if value is None or value == "":
            return []
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                return json.loads(text)
            return [int(part.strip()) for part in text.split(",") if part.strip()]
        return value

    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, value: str) -> str:
        return value.strip().upper()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings instance (use `reset_settings_cache()` in tests)."""
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
