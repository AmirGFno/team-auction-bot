"""Redis CRUD for games and the group→game index.

All functions take an explicit async Redis client (unit tests pass a
fakeredis instance). Key formats are documented in ``src/game/models.py``.
"""

from __future__ import annotations

import logging
import time

from redis.asyncio import Redis

from src.game.models import (
    STATE_CONFIGURING,
    Game,
    generate_game_id,
)

log = logging.getLogger(__name__)


def game_key(game_id: str) -> str:
    return f"game:{game_id}"


def group_active_key(chat_id: int) -> str:
    return f"group:{chat_id}:active_game"


def now_ts() -> int:
    return int(time.time())


async def allocate_game_id(client: Redis) -> str:
    """Generate a game_id not yet used in Redis (retry on collision)."""
    while True:
        game_id = generate_game_id()
        if not await client.exists(game_key(game_id)):
            return game_id


async def get_active_game_id(client: Redis, chat_id: int) -> str | None:
    return await client.get(group_active_key(chat_id))


async def get_game(client: Redis, game_id: str) -> Game | None:
    mapping = await client.hgetall(game_key(game_id))
    return Game.from_redis(mapping)


async def get_by_chat(client: Redis, chat_id: int) -> Game | None:
    """Resolve the group's active game via the index (None if absent)."""
    game_id = await get_active_game_id(client, chat_id)
    if not game_id:
        return None
    return await get_game(client, game_id)


async def create_game(client: Redis, game: Game) -> bool:
    """Persist the game and atomically claim the group index.

    Returns False (and removes the just-written hash) if another game
    claimed the group first — the caller replies with the conflict
    message. Hash is written before the index so a crash can only leave
    an orphan hash, which the inactivity sweeper removes later.
    """
    await client.hset(game_key(game.game_id), mapping=game.to_redis())
    claimed = await client.set(group_active_key(game.chat_id), game.game_id, nx=True)
    if not claimed:
        await client.delete(game_key(game.game_id))
        return False
    return True


async def save_game(client: Redis, game: Game) -> None:
    await client.hset(game_key(game.game_id), mapping=game.to_redis())


async def touch_activity(client: Redis, game: Game) -> None:
    """Refresh last_activity_ts — called on every host interaction."""
    game.last_activity_ts = now_ts()
    await client.hset(game_key(game.game_id), mapping=game.to_redis())


async def delete_game(client: Redis, game: Game) -> None:
    """Delete the game hash and the group index (only if it points here)."""
    await client.delete(game_key(game.game_id))
    if await client.get(group_active_key(game.chat_id)) == game.game_id:
        await client.delete(group_active_key(game.chat_id))


async def scan_configuring_games(client: Redis) -> list[Game]:
    """All games in state=configuring (for the inactivity sweep)."""
    results: list[Game] = []
    async for key in client.scan_iter(match="game:*", count=200):
        if await client.type(key) != "hash":
            continue
        game = Game.from_redis(await client.hgetall(key))
        if game is not None and game.state == STATE_CONFIGURING:
            results.append(game)
    return results
