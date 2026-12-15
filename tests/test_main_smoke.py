"""End-to-end smoke test for src.main.run(): boots, polls, handles SIGTERM
gracefully and closes resources — the Phase 0 "bot starts and stops" path
without touching the real Telegram/Redis/PostgreSQL.
"""

from __future__ import annotations

import asyncio
import os
import signal
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import AsyncMock

import pytest

from src import main as main_mod


class FakeBot:
    """Stands in for aiogram Bot: empty long-polls, then SIGTERMs itself."""

    instances: ClassVar[list[FakeBot]] = []

    def __init__(self, token: str, **kwargs):
        self.token = token
        self.session = SimpleNamespace(close=AsyncMock())
        self.calls = 0
        FakeBot.instances.append(self)

    async def get_updates(self, **kwargs):
        # Real getUpdates suspends on network I/O; yield so the event loop
        # can process the SIGTERM wakeup (a never-yielding stub would
        # monopolise the loop and starve signal handlers).
        await asyncio.sleep(0)
        self.calls += 1
        if self.calls == 1:
            # Handlers are registered before the polling task starts, so by
            # now SIGTERM must be wired to the graceful-stop event.
            os.kill(os.getpid(), signal.SIGTERM)
        if self.calls > 5:
            raise AssertionError("polling did not stop after SIGTERM")
        return []


@pytest.fixture(autouse=True)
def _reset_fake_bots():
    FakeBot.instances.clear()
    yield
    FakeBot.instances.clear()


async def test_run_boots_polls_and_shuts_down_on_sigterm(monkeypatch, redis_client):
    monkeypatch.setattr(main_mod, "Bot", FakeBot)
    monkeypatch.setattr(
        main_mod.redis_store, "get_redis", AsyncMock(return_value=redis_client)
    )
    monkeypatch.setattr(
        main_mod.postgres, "ping_postgres", AsyncMock(return_value=False)
    )
    monkeypatch.setattr(main_mod, "setup_logging", lambda _level: None)  # quiet test

    await asyncio.wait_for(main_mod.run(), timeout=15)

    assert len(FakeBot.instances) == 1
    bot = FakeBot.instances[0]
    assert bot.calls >= 1  # it really polled
    assert bot.session.close.await_count == 1  # resources released


async def test_run_fails_fast_when_redis_is_down(monkeypatch):
    boom = AsyncMock(side_effect=ConnectionError("redis down"))
    monkeypatch.setattr(main_mod.redis_store, "get_redis", boom)

    with pytest.raises(ConnectionError, match="redis down"):
        await main_mod.run()
