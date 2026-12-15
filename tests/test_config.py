"""Configuration parsing tests (src/config.py)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.config import Settings


def make_settings(**overrides) -> Settings:
    base = {
        "bot_token": "123456:SECRET",
        "redis_url": "redis://localhost:6379/0",
        "database_url": "postgresql+asyncpg://u:p@localhost/db",
        "_env_file": None,
    }
    base.update(overrides)
    return Settings(**base)


def test_required_fields_missing_raises(monkeypatch: pytest.MonkeyPatch):
    for var in ("BOT_TOKEN", "REDIS_URL", "DATABASE_URL"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_admin_ids_from_comma_string():
    settings = make_settings(admin_ids="11, 22,33")
    assert settings.admin_ids == [11, 22, 33]


def test_admin_ids_from_json_list():
    settings = make_settings(admin_ids="[11, 22]")
    assert settings.admin_ids == [11, 22]


def test_admin_ids_default_is_empty():
    assert make_settings().admin_ids == []


def test_admin_ids_blank_string_is_empty():
    assert make_settings(admin_ids="  ").admin_ids == []


def test_log_level_normalized_to_uppercase():
    assert make_settings(log_level="debug").log_level == "DEBUG"


def test_secret_values_never_appear_in_repr():
    settings = make_settings()
    assert "SECRET" not in repr(settings)
    assert "SECRET" not in str(settings)
    assert "SECRET" not in f"{settings!r}"
    # ...but are reachable deliberately:
    assert settings.bot_token.get_secret_value() == "123456:SECRET"


def test_polling_timeout_default():
    assert make_settings().polling_timeout == 30
