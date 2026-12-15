"""Dispatcher construction: routers, filters, FSM storage wiring.

Phase 0 registers /start; Phase 1 adds the /startgame setup router.
"""

from __future__ import annotations

from aiogram import Dispatcher, Router
from aiogram.filters import CommandStart
from aiogram.fsm.storage.base import BaseStorage
from aiogram.types import Message

from src.bot.handlers.startgame import create_setup_router
from src.strings import START_TEXT


async def cmd_start(message: Message) -> None:
    """/start — greet the user (Persian, see docs/MESSAGES.md)."""
    await message.answer(START_TEXT)


def build_dispatcher(storage: BaseStorage | None = None) -> Dispatcher:
    """Build the application dispatcher.

    ``storage`` is the FSM storage — production passes a RedisStorage so
    FSM state survives restarts; tests may omit it (MemoryStorage).
    A fresh router tree is created per dispatcher (a Router can belong to
    only one parent).
    """
    dp = Dispatcher() if storage is None else Dispatcher(storage=storage)

    core = Router(name="core")
    core.message.register(cmd_start, CommandStart())
    dp.include_router(core)
    dp.include_router(create_setup_router())
    return dp
