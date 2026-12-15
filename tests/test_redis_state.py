"""Redis state-primitive tests: offset persistence, idempotency ledger,
auction-deadline recovery scan (Phase 0 stub)."""

from __future__ import annotations

from src.db import redis as redis_store
from src.db.redis import (
    PROCESSED_UPDATES_KEY,
    UPDATE_OFFSET_KEY,
    load_update_offset,
    mark_update_processed,
    save_update_offset,
    scan_auction_deadlines,
    was_update_processed,
)


async def test_offset_roundtrip(redis_client):
    assert await load_update_offset(redis_client) is None
    await save_update_offset(redis_client, 7)
    assert await load_update_offset(redis_client) == 7
    await save_update_offset(redis_client, 8)
    assert await load_update_offset(redis_client) == 8


async def test_offset_survives_client_replacement(redis_client):
    """A new 'process' (same Redis) resumes from the persisted offset."""
    await save_update_offset(redis_client, 42)
    # simulate restart: fresh reads through a brand-new call path
    assert await load_update_offset(redis_client) == 42
    stored = await redis_client.get(UPDATE_OFFSET_KEY)
    assert stored == "42"  # plain string, no pickling — survives anything


async def test_invalid_offset_is_ignored(redis_client):
    await redis_client.set(UPDATE_OFFSET_KEY, "not-a-number")
    assert await load_update_offset(redis_client) is None


async def test_processed_ledger_marks_once(redis_client):
    assert await was_update_processed(redis_client, 100) is False
    await mark_update_processed(redis_client, 100)
    assert await was_update_processed(redis_client, 100) is True
    # re-marking is harmless
    await mark_update_processed(redis_client, 100)
    assert await was_update_processed(redis_client, 100) is True


async def test_processed_ledger_prunes_old_entries(redis_client, monkeypatch):
    monkeypatch.setattr(redis_store, "PROCESSED_UPDATES_KEEP", 10)
    for update_id in range(1, 31):
        await mark_update_processed(redis_client, update_id)
    # ids <= 30-10 pruned; recent ones kept
    assert await was_update_processed(redis_client, 5) is False
    assert await was_update_processed(redis_client, 21) is True
    remaining = await redis_client.zcard(PROCESSED_UPDATES_KEY)
    assert remaining == 10


async def test_scan_auction_deadlines_reads_hashes_only(redis_client):
    await redis_client.hset("game:a", mapping={"auction_end_ts": "1000"})
    await redis_client.hset("game:b", mapping={"phase": "setup"})  # no deadline
    await redis_client.hset("game:c", mapping={"auction_end_ts": "not-a-ts"})
    await redis_client.sadd("game:active", "a")  # set, not a game hash
    await redis_client.set("game:loose", "x")  # plain string

    results = await scan_auction_deadlines(redis_client)
    assert results == [("game:a", 1000)]


async def test_scan_auction_deadlines_sorted_by_time(redis_client):
    await redis_client.hset("game:late", mapping={"auction_end_ts": "2000"})
    await redis_client.hset("game:soon", mapping={"auction_end_ts": "500"})
    results = await scan_auction_deadlines(redis_client)
    assert [key for key, _ in results] == ["game:soon", "game:late"]
