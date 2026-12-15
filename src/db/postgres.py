"""PostgreSQL access (SQLAlchemy 2 async + asyncpg).

Phase 0 only proves connectivity; the finished-game archive and global
ranking tables arrive in Phase 9. The engine is created lazily so the bot
can start (and keep polling) even if the database is briefly unreachable —
archive features simply stay degraded until it is back.
"""

from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.config import get_settings

log = logging.getLogger(__name__)

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def init_postgres() -> async_sessionmaker[AsyncSession]:
    """Create the engine/session factory once (idempotent)."""
    global _engine, _sessionmaker
    if _sessionmaker is None:
        url = get_settings().database_url.get_secret_value()
        _engine = create_async_engine(url, pool_pre_ping=True, pool_recycle=1800)
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _sessionmaker


async def ping_postgres() -> bool:
    """Cheap connectivity check; logs only the error type (no DSN secrets)."""
    try:
        factory = init_postgres()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        return True
    except Exception as exc:  # noqa: BLE001 — degraded mode by design
        log.warning("postgres unavailable (%s)", type(exc).__name__)
        return False


async def close_postgres() -> None:
    """Dispose the engine (idempotent)."""
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _sessionmaker = None
        log.info("postgres connections closed")


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Return the session factory, initialising it on first use."""
    return init_postgres()
