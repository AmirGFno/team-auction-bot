"""Entry point — ``python -m src.main``.

Long-polling (aiogram) runner designed for GitHub Actions:

- the process is stateless: everything durable lives in Redis/PostgreSQL;
- the getUpdates offset is persisted in Redis after every update, so a
  restarted workflow run resumes exactly where the previous one stopped;
- update processing is idempotent (ledger of processed update_ids);
- on startup, persisted auction deadlines are scanned and logged
  (Phase 4 schedules their resolution);
- SIGINT/SIGTERM trigger a graceful shutdown: in-flight getUpdates is
  cancelled, resources are closed, and the offset is already on disk.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import time
from contextlib import suppress

from aiogram import Bot, Dispatcher
from aiogram.exceptions import (
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramUnauthorizedError,
)
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import Update

from src.bot.dispatcher import build_dispatcher
from src.bot.keyboards.setup import empty_keyboard
from src.config import get_settings
from src.db import postgres
from src.db import redis as redis_store
from src.db.redis import (
    Redis,
    load_update_offset,
    mark_update_processed,
    save_update_offset,
    scan_auction_deadlines,
    was_update_processed,
)
from src.game import store as game_store
from src.game.models import SETUP_INACTIVITY_SECONDS
from src.strings import SETUP_TIMEOUT_TEXT

log = logging.getLogger("auction_bot")

#: FSM state/data TTL (safety net so orphaned FSM keys self-expire).
FSM_TTL_SECONDS = 7200
#: Pause between network-error retries (s).
NETWORK_RETRY_DELAY = 3
#: How often the background sweeper checks setup inactivity (s).
SETUP_SWEEP_INTERVAL = 60


def setup_logging(level: str) -> None:
    """Structured-ish plain-text logging; no secrets ever reach the logs."""
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )
    logging.getLogger("aiogram").setLevel(logging.INFO)
    logging.getLogger("aiohttp").setLevel(logging.WARNING)


async def recover_deadlines(client: Redis) -> None:
    """Phase 0 recovery stub: report persisted auction deadlines.

    Full recovery (resolve deadlines already in the past, schedule asyncio
    tasks for future ones, reschedule lobby/host-inactivity timers) is
    implemented in Phase 4 — deadlines are always unix timestamps in Redis.
    """
    deadlines = await scan_auction_deadlines(client)
    if not deadlines:
        log.info("recovery: no persisted auction deadlines found")
        return
    now = int(time.time())
    for game_key, end_ts in deadlines:
        log.info(
            "recovery: auction deadline game=%s end_ts=%d (%+ds from now)",
            game_key,
            end_ts,
            end_ts - now,
        )


async def poll_updates(
    bot: Bot, dp: Dispatcher, client: Redis, stop: asyncio.Event
) -> None:
    """Long-polling loop with durable offset and idempotent dispatch."""
    settings = get_settings()
    offset = await load_update_offset(client)
    log.info(
        "polling started (offset=%s, timeout=%ss)",
        offset if offset is not None else "none",
        settings.polling_timeout,
    )

    while not stop.is_set():
        try:
            updates: list[Update] = await bot.get_updates(
                offset=offset,
                timeout=settings.polling_timeout,
                request_timeout=settings.polling_timeout + 30,
                allowed_updates=dp.resolve_used_update_types(),
            )
        except asyncio.CancelledError:
            raise
        except TelegramUnauthorizedError:
            log.critical("BOT_TOKEN rejected by Telegram — check GitHub Secrets")
            raise
        except TelegramRetryAfter as exc:
            log.warning("flood control from Telegram: sleeping %ss", exc.retry_after)
            await asyncio.sleep(exc.retry_after)
            continue
        except (TelegramNetworkError, TimeoutError) as exc:
            log.warning(
                "network error (%s) — retrying in %ss",
                type(exc).__name__,
                NETWORK_RETRY_DELAY,
            )
            await asyncio.sleep(NETWORK_RETRY_DELAY)
            continue

        for update in updates:
            if await was_update_processed(client, update.update_id):
                log.debug("duplicate update_id=%s skipped", update.update_id)
            else:
                try:
                    await dp.feed_update(bot, update)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # A crashing handler must not kill the polling loop.
                    log.exception("handler failed update_id=%s", update.update_id)
                await mark_update_processed(client, update.update_id)
            # Persist the offset after every update so a restart never
            # re-processes this batch.
            offset = update.update_id + 1
            await save_update_offset(client, offset)

    log.info("polling stopped (offset=%s)", offset)


async def cleanup_expired_setup(bot: Bot, client: Redis) -> int:
    """Resolve setup games whose 5-minute inactivity deadline passed.

    Deadlines are unix timestamps in Redis (``last_activity_ts``), so this
    is a pure "check and resolve": startup runs it once to catch up after
    restarts, and a background task repeats it every SETUP_SWEEP_INTERVAL.
    """
    now = game_store.now_ts()
    removed = 0
    for game in await game_store.scan_configuring_games(client):
        if game.last_activity_ts + SETUP_INACTIVITY_SECONDS > now:
            continue  # host still active
        await game_store.delete_game(client, game)
        removed += 1
        log.info("setup expired: game=%s chat=%s", game.game_id, game.chat_id)
        if game.menu_message_id is not None:
            try:
                await bot.edit_message_text(
                    chat_id=game.chat_id,
                    message_id=game.menu_message_id,
                    text=SETUP_TIMEOUT_TEXT,
                    reply_markup=empty_keyboard(),
                )
            except Exception as exc:  # noqa: BLE001 — message deleted/bot kicked
                log.debug("timeout edit failed: %s", type(exc).__name__)
    return removed


async def setup_sweep_loop(bot: Bot, client: Redis, stop: asyncio.Event) -> None:
    """Background inactivity sweeper — checks timestamps, never sleeps on
    a per-game timer, so restarts lose nothing (startup sweep catches up)."""
    while not stop.is_set():
        try:
            await cleanup_expired_setup(bot, client)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("setup sweep failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=SETUP_SWEEP_INTERVAL)
        except TimeoutError:
            pass  # interval elapsed — sweep again


async def run() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    log.info("starting auction bot (pid=%s)", os.getpid())

    client = await redis_store.get_redis()
    await recover_deadlines(client)

    if await postgres.ping_postgres():
        log.info("postgres reachable")
    else:
        log.warning("postgres unreachable — archive/ranking features stay degraded")

    bot = Bot(token=settings.bot_token.get_secret_value())
    storage = RedisStorage(client, state_ttl=FSM_TTL_SECONDS, data_ttl=FSM_TTL_SECONDS)
    dp = build_dispatcher(storage)

    # Startup recovery: resolve setup games whose inactivity deadline
    # passed while the process was down (timestamps live in Redis).
    expired = await cleanup_expired_setup(bot, client)
    if expired:
        log.info("recovery: cancelled %d expired setup game(s)", expired)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)

    poll_task = asyncio.create_task(poll_updates(bot, dp, client, stop), name="polling")
    sweep_task = asyncio.create_task(
        setup_sweep_loop(bot, client, stop), name="setup-sweeper"
    )
    stop_waiter = asyncio.create_task(stop.wait(), name="stop-waiter")
    try:
        with suppress(Exception):
            await dp.emit_startup(bot)
        # Wait until either the signal arrives or polling crashes.
        await asyncio.wait(
            {poll_task, stop_waiter}, return_when=asyncio.FIRST_COMPLETED
        )
        if poll_task.done():
            poll_task.result()  # re-raise a polling crash (if any)
        else:
            log.info("shutdown signal received — stopping gracefully")
    finally:
        stop_waiter.cancel()
        sweep_task.cancel()
        if not poll_task.done():
            poll_task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await poll_task
        with suppress(asyncio.CancelledError, Exception):
            await sweep_task
        with suppress(Exception):
            await dp.emit_shutdown(bot)
        with suppress(Exception):
            await bot.session.close()
        await redis_store.close_redis()
        await postgres.close_postgres()
        log.info("shutdown complete")


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except Exception:
        logging.getLogger("auction_bot").exception("fatal error")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
