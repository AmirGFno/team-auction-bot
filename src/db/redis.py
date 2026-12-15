"""Redis access and durable state primitives.

Everything that must survive a process restart lives in Redis: the Telegram
update offset, the idempotency ledger of processed update ids, game state
and all timer deadlines (stored as unix timestamps — never as in-process
tasks alone).

Key conventions (see docs/SPEC.md):

- ``tg:update_offset``          STRING  next getUpdates offset
- ``tg:processed_updates``     ZSET    update_id ledger (score = update_id)
- ``game:active``              SET     ids of unfinished games
- ``game:{game_id}``           HASH    one game record
- ``user:game:{user_id}`\"      STRING  the game a user is currently in
"""

from __future__ import annotations

import logging
from typing import Any

from redis.asyncio import Redis

from src.config import get_settings

log = logging.getLogger(__name__)

UPDATE_OFFSET_KEY = "tg:update_offset"
PROCESSED_UPDATES_KEY = "tg:processed_updates"
#: How many recent update ids to keep in the idempotency ledger.
PROCESSED_UPDATES_KEEP = 5_000
ACTIVE_GAMES_KEY = "game:active"
GAME_KEY_PREFIX = "game:"
#: Field on the game hash holding the auction deadline (unix timestamp).
AUCTION_DEADLINE_FIELD = "auction_end_ts"

_client: Redis | None = None


async def get_redis() -> Redis:
    """Return the shared async Redis client (connect + ping on first use)."""
    global _client
    if _client is None:
        url = get_settings().redis_url.get_secret_value()
        _client = Redis.from_url(url, decode_responses=True)
        await _client.ping()
        log.info("redis connected")
    return _client


async def close_redis() -> None:
    """Close the shared client (idempotent)."""
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None
        log.info("redis closed")


# --------------------------------------------------------------------------
# Update offset & idempotency
# --------------------------------------------------------------------------


async def load_update_offset(client: Redis) -> int | None:
    """Return the persisted getUpdates offset, or None on first run."""
    raw = await client.get(UPDATE_OFFSET_KEY)
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        log.warning("invalid update offset %r in redis — starting fresh", raw)
        return None


async def save_update_offset(client: Redis, offset: int) -> None:
    """Persist the next offset to fetch (called after every update)."""
    await client.set(UPDATE_OFFSET_KEY, str(offset))


async def was_update_processed(client: Redis, update_id: int) -> bool:
    """True if this update_id was already handled (idempotency ledger)."""
    score = await client.zscore(PROCESSED_UPDATES_KEY, str(update_id))
    return score is not None


async def mark_update_processed(client: Redis, update_id: int) -> None:
    """Record update_id as processed and prune the ledger to its last entries."""
    await client.zadd(PROCESSED_UPDATES_KEY, {str(update_id): update_id})
    await client.zremrangebyscore(
        PROCESSED_UPDATES_KEY, "-inf", update_id - PROCESSED_UPDATES_KEEP
    )


# --------------------------------------------------------------------------
# Startup recovery (Phase 0 stub — full scheduling lands in Phase 4)
# --------------------------------------------------------------------------


async def scan_auction_deadlines(client: Redis) -> list[tuple[str, int]]:
    """Return ``[(game_key, auction_end_ts), ...]`` for every known game.

    Phase 0 only *reports* these deadlines; Phase 4 schedules resolution
    tasks for them (past → resolve now, future → schedule asyncio task).
    """
    results: list[tuple[str, int]] = []
    async for key in client.scan_iter(match=f"{GAME_KEY_PREFIX}*", count=200):
        if await client.type(key) != "hash":
            continue
        raw: Any = await client.hget(key, AUCTION_DEADLINE_FIELD)
        if raw is None:
            continue
        try:
            results.append((key, int(raw)))
        except (TypeError, ValueError):
            log.warning(
                "invalid %s=%r on %s — ignored", AUCTION_DEADLINE_FIELD, raw, key
            )
    return sorted(results, key=lambda item: item[1])
