"""Polling-loop tests: durable offset, idempotent dispatch, crash isolation.

These simulate two consecutive workflow runs against the same Redis —
exactly the Phase 0 acceptance criterion ("offset survives two consecutive
runs, no duplicate handling").
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
from datetime import UTC, datetime

from aiogram.types import Update

from src.db.redis import load_update_offset
from src.main import poll_updates

WAIT_TIMEOUT = 5.0


def make_update(update_id: int, text: str = "/start") -> Update:
    return Update.model_validate(
        {
            "update_id": update_id,
            "message": {
                "message_id": update_id,
                "date": int(datetime.now(UTC).timestamp()),
                "chat": {"id": 42, "type": "private"},
                "from": {"id": 42, "is_bot": False, "first_name": "Test"},
                "text": text,
            },
        }
    )


class StubBot:
    """Returns queued batches, then idles (like an empty long-poll)."""

    def __init__(self, batches: list[list[Update]]):
        self._batches = list(batches)
        self.requested_offsets: list[int | None] = []

    async def get_updates(
        self,
        offset=None,
        limit=None,
        timeout=None,
        allowed_updates=None,
        request_timeout=None,
    ):
        self.requested_offsets.append(offset)
        if self._batches:
            return self._batches.pop(0)
        await asyncio.Event().wait()  # idle until cancelled


class StubDp:
    def __init__(self, fail_on: set[int] | None = None):
        self.fed: list[int] = []
        self._fail_on = fail_on or set()

    def resolve_used_update_types(self) -> list[str]:
        return ["message"]

    async def feed_update(self, bot, update: Update) -> None:
        if update.update_id in self._fail_on:
            raise RuntimeError("handler exploded")
        self.fed.append(update.update_id)


async def poll_until_offset(bot, dp, client, target: int) -> None:
    """Run poll_updates until Redis holds `target` as the offset, then stop."""
    stop = asyncio.Event()
    task = asyncio.create_task(poll_updates(bot, dp, client, stop))
    try:
        with suppress(asyncio.TimeoutError):
            async with asyncio.timeout(WAIT_TIMEOUT):
                while True:
                    current = await load_update_offset(client)
                    if current == target:
                        return
                    if task.done():
                        task.result()  # surface a crash immediately
                    await asyncio.sleep(0.005)
        raise AssertionError(f"offset never reached {target} (fed={dp.fed})")
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def test_offset_persists_across_consecutive_runs(redis_client):
    # --- run 1: fresh Redis, two updates arrive -------------------------
    bot1 = StubBot([[make_update(1), make_update(2)]])
    dp1 = StubDp()
    await poll_until_offset(bot1, dp1, redis_client, target=3)
    assert dp1.fed == [1, 2]
    assert bot1.requested_offsets[0] is None  # first run starts from scratch

    # --- run 2: "restart" (new bot/dp, same Redis) ----------------------
    # Telegram would deliver id>=3 only; we also feed a stale duplicate of
    # update 2 to prove the idempotency ledger skips it.
    bot2 = StubBot([[make_update(2), make_update(3)]])
    dp2 = StubDp()
    await poll_until_offset(bot2, dp2, redis_client, target=4)
    assert bot2.requested_offsets[0] == 3  # resumed, not re-fetched
    assert dp2.fed == [3]  # duplicate update 2 NOT re-handled
    assert await load_update_offset(redis_client) == 4


async def test_crashing_handler_does_not_kill_polling(redis_client):
    bot = StubBot([[make_update(1), make_update(2)]])
    dp = StubDp(fail_on={1})
    await poll_until_offset(bot, dp, redis_client, target=3)
    assert dp.fed == [2]  # update 1 crashed, update 2 still processed
    assert await load_update_offset(redis_client) == 3


async def test_stop_before_first_poll_makes_no_requests(redis_client):
    bot = StubBot([])
    dp = StubDp()
    stop = asyncio.Event()
    stop.set()
    await asyncio.wait_for(poll_updates(bot, dp, redis_client, stop), timeout=1)
    assert bot.requested_offsets == []
