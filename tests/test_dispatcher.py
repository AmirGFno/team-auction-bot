"""Dispatcher wiring tests."""

from __future__ import annotations

from src.bot.dispatcher import build_dispatcher


def test_start_handler_is_registered():
    dp = build_dispatcher()
    # Phase 1 adds callback_query (setup menu) alongside message
    assert set(dp.resolve_used_update_types()) == {"message", "callback_query"}


def test_dispatcher_accepts_fsm_storage(redis_client):
    from aiogram.fsm.storage.redis import RedisStorage

    storage = RedisStorage(redis_client, state_ttl=60, data_ttl=60)
    dp = build_dispatcher(storage)
    assert dp.storage is storage


def test_build_dispatcher_is_reusable():
    """Each call builds an independent dispatcher (router parents reset)."""
    dp1 = build_dispatcher()
    dp2 = build_dispatcher()
    assert dp1 is not dp2
    assert dp1.resolve_used_update_types() == dp2.resolve_used_update_types()
    assert set(dp1.resolve_used_update_types()) == {"message", "callback_query"}


async def test_start_text_documented_in_messages_md():
    """docs/MESSAGES.md is the single source of truth — every implemented
    string must appear there verbatim."""
    from pathlib import Path

    from src.strings import START_TEXT

    doc = (Path(__file__).resolve().parents[1] / "docs" / "MESSAGES.md").read_text(
        encoding="utf-8"
    )
    assert START_TEXT in doc, "START_TEXT missing/out of sync in docs/MESSAGES.md"


async def test_start_handler_replies_in_persian():
    from src.bot.dispatcher import cmd_start
    from src.strings import START_TEXT

    class StubMessage:
        def __init__(self):
            self.answers: list[str] = []

        async def answer(self, text: str):
            self.answers.append(text)

    message = StubMessage()
    await cmd_start(message)
    assert message.answers == [START_TEXT]
    assert "/startgame" in START_TEXT  # points users at the game command
    assert "مزایده" in START_TEXT  # Persian greeting, not English
