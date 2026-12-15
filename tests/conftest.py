"""Shared pytest fixtures."""

from __future__ import annotations

import pytest
from fakeredis import FakeAsyncRedis

from src.config import reset_settings_cache


@pytest.fixture(autouse=True)
def app_env(monkeypatch: pytest.MonkeyPatch):
    """Provide config env vars and refresh the settings cache per test."""
    monkeypatch.setenv("BOT_TOKEN", "123456:TEST-TOKEN")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+asyncpg://test:test@localhost:5432/test"
    )
    reset_settings_cache()
    yield
    reset_settings_cache()


@pytest.fixture
async def redis_client():
    """In-memory async Redis stand-in with the same API as production."""
    client = FakeAsyncRedis(decode_responses=True)
    yield client
    await client.aclose()
