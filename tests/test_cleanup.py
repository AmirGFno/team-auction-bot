"""Tests for scripts/cleanup.py — expired lobby/setup entry removal."""

from __future__ import annotations

from scripts.cleanup import cleanup_expired_games

NOW = 1_000


async def test_expired_setup_game_is_removed(redis_client):
    await redis_client.hset(
        "game:g1",
        mapping={
            "phase": "setup",
            "host_id": "10",
            "players": "[20, 30]",
            "host_inactive_ts": str(NOW - 1),
        },
    )
    await redis_client.sadd("game:active", "g1")
    await redis_client.set("user:game:10", "g1")
    await redis_client.set("user:game:20", "g1")
    await redis_client.set("user:game:30", "g1")

    removed = await cleanup_expired_games(redis_client, now=NOW)

    assert removed == 1
    assert not await redis_client.exists("game:g1")
    assert not await redis_client.sismember("game:active", "g1")
    assert await redis_client.get("user:game:10") is None
    assert await redis_client.get("user:game:20") is None
    assert await redis_client.get("user:game:30") is None


async def test_valid_lobby_game_is_kept(redis_client):
    await redis_client.hset(
        "game:g2",
        mapping={"phase": "lobby", "lobby_end_ts": str(NOW + 60)},
    )
    await redis_client.sadd("game:active", "g2")

    removed = await cleanup_expired_games(redis_client, now=NOW)

    assert removed == 0
    assert await redis_client.exists("game:g2")
    assert await redis_client.sismember("game:active", "g2")


async def test_expired_lobby_game_is_removed(redis_client):
    await redis_client.hset(
        "game:g3", mapping={"phase": "lobby", "lobby_end_ts": str(NOW - 5)}
    )
    removed = await cleanup_expired_games(redis_client, now=NOW)
    assert removed == 1
    assert not await redis_client.exists("game:g3")


async def test_auction_phase_is_left_alone(redis_client):
    """Auction deadlines are the bot's job (Phase 4), not cleanup's."""
    await redis_client.hset(
        "game:g4",
        mapping={"phase": "auction", "auction_end_ts": str(NOW - 999)},
    )
    removed = await cleanup_expired_games(redis_client, now=NOW)
    assert removed == 0
    assert await redis_client.exists("game:g4")


async def test_missing_deadline_is_never_guessed(redis_client):
    await redis_client.hset("game:g5", mapping={"phase": "setup", "host_id": "1"})
    removed = await cleanup_expired_games(redis_client, now=NOW)
    assert removed == 0
    assert await redis_client.exists("game:g5")


async def test_binding_to_other_game_is_not_deleted(redis_client):
    await redis_client.hset(
        "game:g6",
        mapping={"phase": "setup", "host_id": "10", "host_inactive_ts": str(NOW - 1)},
    )
    await redis_client.set("user:game:10", "SOMEOTHERGAME")

    removed = await cleanup_expired_games(redis_client, now=NOW)

    assert removed == 1
    # user still belongs to their other game
    assert await redis_client.get("user:game:10") == "SOMEOTHERGAME"
