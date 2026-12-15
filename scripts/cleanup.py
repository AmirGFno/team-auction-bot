#!/usr/bin/env python3
"""Remove expired lobby/setup game entries from Redis.

Runs as a separate job in .github/workflows/bot-runner.yml *before* the bot
starts, so a fresh process never loads deadlines that already passed.

Cleanup rules (key conventions documented in docs/SPEC.md):
- ``game:{id}`` hashes in phase ``setup`` expire when ``host_inactive_ts``
  is in the past;
- ``game:{id}`` hashes in phase ``lobby`` expire when ``lobby_end_ts``
  is in the past;
- an expired game is deleted together with its ``game:active`` membership
  and any ``user:game:{user_id}`` bindings pointing at it.

Usable directly (``python scripts/cleanup.py``) or as a module
(``scripts.cleanup.cleanup_expired_games(client)``) — the latter is what
the unit tests use.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from pathlib import Path

# Allow running as a plain script from any working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from redis.asyncio import Redis

from src.db.redis import ACTIVE_GAMES_KEY, close_redis, get_redis

log = logging.getLogger("cleanup")

GAME_KEY_PREFIX = "game:"
#: Phase → deadline field that decides expiry (docs/SPEC.md).
EXPIRED_PHASE_DEADLINES = {
    "setup": "host_inactive_ts",
    "lobby": "lobby_end_ts",
}


async def cleanup_expired_games(client: Redis, now: int | None = None) -> int:
    """Delete expired setup/lobby games; return how many were removed."""
    now = int(time.time()) if now is None else now
    removed = 0
    async for key in client.scan_iter(match=f"{GAME_KEY_PREFIX}*", count=200):
        if await client.type(key) != "hash":
            continue
        fields = await client.hgetall(key)
        phase = fields.get("phase", "")
        deadline_field = EXPIRED_PHASE_DEADLINES.get(phase)
        if deadline_field is None:
            continue
        raw_deadline = fields.get(deadline_field)
        if raw_deadline is None:
            continue  # no deadline recorded — never guess
        try:
            deadline = int(raw_deadline)
        except ValueError:
            log.warning(
                "invalid %s=%r on %s — skipped", deadline_field, raw_deadline, key
            )
            continue
        if deadline > now:
            continue  # still valid

        game_id = key.removeprefix(GAME_KEY_PREFIX)
        await client.srem(ACTIVE_GAMES_KEY, game_id)

        # Drop per-user bindings, but only if they point at this game.
        user_ids: list[str] = []
        host_id = fields.get("host_id")
        if host_id:
            user_ids.append(str(host_id))
        try:
            user_ids.extend(str(uid) for uid in json.loads(fields.get("players", "[]")))
        except (TypeError, ValueError, json.JSONDecodeError):
            log.warning("invalid players list on %s — host binding only", key)
        for user_id in dict.fromkeys(user_ids):
            binding = f"user:game:{user_id}"
            if await client.get(binding) == game_id:
                await client.delete(binding)

        await client.delete(key)
        removed += 1
        log.info(
            "removed expired game id=%s phase=%s deadline=%d", game_id, phase, deadline
        )
    return removed


async def main() -> None:
    from src.config import get_settings

    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )
    client = await get_redis()
    try:
        removed = await cleanup_expired_games(client)
        log.info("cleanup finished: %d expired game(s) removed", removed)
    finally:
        await close_redis()


if __name__ == "__main__":
    asyncio.run(main())
