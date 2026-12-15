"""Integration test: the real bot against a fake Telegram Bot API.

Covers the Phase 0 acceptance criterion end-to-end:

1. start the bot (`src.main.run`) against a local fake Telegram API;
2. the fake API serves 3 updates → all 3 handled (real /start handler,
   real dispatcher, real aiogram session over HTTP);
3. SIGTERM arrives mid-polling → graceful shutdown;
4. offset in Redis reflects all 3 processed updates (== 4);
5. restart the bot — the fake API re-delivers a duplicate update and
   the idempotency ledger prevents duplicate processing.
"""

from __future__ import annotations

import asyncio
import os
import signal
import time
from collections import deque
from contextlib import suppress
from typing import Any
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiohttp import web

from src import main as main_mod
from src.db.redis import load_update_offset, was_update_processed
from src.strings import START_TEXT


def make_update(update_id: int, text: str = "/start") -> dict[str, Any]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "date": int(time.time()),
            "chat": {"id": 42, "type": "private"},
            "from": {"id": 42, "is_bot": False, "first_name": "Test"},
            "text": text,
        },
    }


class FakeTelegramServer:
    """Minimal Telegram Bot API stand-in: multipart POST → JSON."""

    def __init__(self) -> None:
        #: offset carried by every getUpdates call (None on the first)
        self.getupdates_offsets: list[str | None] = []
        self.sent_messages: list[dict[str, Any]] = []
        #: scripted getUpdates batches, consumed one per call
        self.script: deque[list[dict[str, Any]]] = deque()
        self.base_url: str | None = None
        self._runner: web.AppRunner | None = None

    async def start(self) -> None:
        app = web.Application()
        app.router.add_route("POST", "/bot{token}/{method}", self._handle)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        self.base_url = f"http://127.0.0.1:{port}"

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()

    async def _handle(self, request: web.Request) -> web.Response:
        method = request.match_info["method"]
        form = await request.post()
        if method == "getUpdates":
            self.getupdates_offsets.append(form.get("offset"))
            # emulate a (very fast) long-poll turnaround
            await asyncio.sleep(0.01)
            batch = self.script.popleft() if self.script else []
            return web.json_response({"ok": True, "result": batch})
        if method == "sendMessage":
            self.sent_messages.append(dict(form))
            return web.json_response(
                {
                    "ok": True,
                    "result": {
                        "message_id": len(self.sent_messages),
                        "date": int(time.time()),
                        "chat": {
                            "id": int(form.get("chat_id", "0")),
                            "type": "private",
                        },
                        "from": {"id": 1, "is_bot": True, "first_name": "bot"},
                        "text": form.get("text", ""),
                    },
                }
            )
        return web.json_response(
            {"ok": False, "description": "unknown method"}, status=404
        )


@pytest.fixture
async def fake_tg():
    server = FakeTelegramServer()
    await server.start()
    yield server
    await server.stop()


async def wait_until(predicate, *, task, what: str, timeout: float = 10.0) -> None:
    """Wait for a sync predicate; surface a crashed run() immediately."""
    try:
        async with asyncio.timeout(timeout):
            while not predicate():
                if task.done():
                    task.result()
                await asyncio.sleep(0.005)
    except TimeoutError:
        raise AssertionError(f"timed out waiting for {what}") from None


async def wait_for_offset(
    client, expected: int, *, task, timeout: float = 10.0
) -> None:
    try:
        async with asyncio.timeout(timeout):
            while await load_update_offset(client) != expected:
                if task.done():
                    task.result()
                await asyncio.sleep(0.005)
    except TimeoutError:
        raise AssertionError(f"offset never reached {expected}") from None


async def test_sigterm_mid_polling_and_restart_without_duplicates(
    monkeypatch: pytest.MonkeyPatch, redis_client, fake_tg: FakeTelegramServer
):
    assert fake_tg.base_url is not None

    def bot_factory(token: str) -> Bot:
        session = AiohttpSession(api=TelegramAPIServer.from_base(fake_tg.base_url))
        return Bot(token=token, session=session)

    monkeypatch.setattr(main_mod, "Bot", bot_factory)
    monkeypatch.setattr(
        main_mod.redis_store, "get_redis", AsyncMock(return_value=redis_client)
    )
    monkeypatch.setattr(
        main_mod.postgres, "ping_postgres", AsyncMock(return_value=False)
    )
    monkeypatch.setattr(main_mod, "setup_logging", lambda _level: None)

    # --- run 1: three updates arrive, SIGTERM mid-polling ---------------
    fake_tg.script.append([make_update(1), make_update(2), make_update(3)])
    run1 = asyncio.create_task(main_mod.run())
    try:
        await wait_for_offset(redis_client, 4, task=run1)
        # all 3 updates processed; the loop is now in its next long-poll
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.wait_for(run1, timeout=10)
    finally:
        if not run1.done():
            run1.cancel()
            with suppress(asyncio.CancelledError):
                await run1
        else:
            run1.exception()  # mark retrieved on failure paths

    assert fake_tg.getupdates_offsets[0] is None  # truly fresh start
    assert len(fake_tg.sent_messages) == 3
    assert all(msg["text"] == START_TEXT for msg in fake_tg.sent_messages)
    assert await load_update_offset(redis_client) == 4  # max(update_id) + 1
    for update_id in (1, 2, 3):
        assert await was_update_processed(redis_client, update_id)

    # --- restart: fake API re-delivers update 3 despite the offset ------
    calls_before = len(fake_tg.getupdates_offsets)
    fake_tg.script.append([make_update(3)])  # duplicate on the wire
    run2 = asyncio.create_task(main_mod.run())
    try:
        await wait_until(
            lambda: len(fake_tg.getupdates_offsets) >= calls_before + 2,
            task=run2,
            what="the restarted run to re-poll after handling the duplicate",
        )
        # first call of run2 resumed from the persisted offset
        assert fake_tg.getupdates_offsets[calls_before] == "4"
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.wait_for(run2, timeout=10)
    finally:
        if not run2.done():
            run2.cancel()
            with suppress(asyncio.CancelledError):
                await run2
        else:
            run2.exception()

    # idempotency ledger: the duplicate produced no second /start reply
    assert len(fake_tg.sent_messages) == 3
    assert await load_update_offset(redis_client) == 4
    for update_id in (1, 2, 3):
        assert await was_update_processed(redis_client, update_id)
