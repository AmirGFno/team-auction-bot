"""Phase 1: /startgame command and the interactive setup menu.

Flow (docs/SPEC.md §10 — Setup menu):
- /startgame preconditions in order: active game → group too small →
  create game + send menu. "User already in another game" is NOT
  checked here (that's /join, Phase 3 — hosts may run games in several
  groups).
- Every setup callback resolves the game by chat_id, enforces
  host-only (alert, no edit), refreshes ``last_activity_ts`` (the
  5-minute inactivity deadline is a Redis timestamp, never a task),
  and edits the SAME menu message.
- ``cancel``/``continue`` embed game_id to make stale clicks harmless.
"""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InaccessibleMessage, Message

from src.bot.keyboards import setup as kb
from src.db.redis import get_redis
from src.game import store
from src.game.models import (
    AUCTION_TYPES,
    BUDGET_PRESETS,
    CAPACITY_MAX,
    CAPACITY_MIN,
    MODES,
    TEAM_SIZE_MAX,
    TEAM_SIZE_MIN,
    Game,
)
from src.strings import (
    AUCTION_TYPE_MENU_TITLE,
    BUDGET_MENU_TITLE,
    CANCELLED_TEXT,
    CAPACITY_BELOW_JOINED,
    CAPACITY_MENU_TITLE,
    CONTINUE_PLACEHOLDER,
    MODE_MENU_TITLE,
    NO_ACTIVE_GAME,
    NOT_HOST,
    ROUNDS_MENU_TITLE,
    STALE_GAME,
    STARTGAME_CONFLICT,
    STARTGAME_TOO_SMALL,
    TEAM_SIZE_MENU_TITLE,
    fa,
    setup_menu_text,
)

log = logging.getLogger(__name__)

#: Sentinel: "do not touch the existing reply markup".
_KEEP = object()


def _parse_int(raw: str) -> int | None:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


async def _edit(message: Message, text: str, reply_markup=_KEEP) -> None:
    """Edit the menu message; harmless failures (e.g. "not modified")
    are logged and swallowed so the callback answer still goes out."""
    kwargs = {} if reply_markup is _KEEP else {"reply_markup": reply_markup}
    try:
        await message.edit_text(text, **kwargs)
    except TelegramBadRequest as exc:
        log.debug("edit skipped: %s", exc.message)


async def _to_main_menu(message: Message, game: Game, host_name: str) -> None:
    await _edit(message, setup_menu_text(game, host_name), kb.main_menu_keyboard(game))


# ---------------------------------------------------------------------------
# /startgame
# ---------------------------------------------------------------------------


async def cmd_startgame(message: Message, bot: Bot) -> None:
    """Create a game and post the setup menu (preconditions in order)."""
    client = await get_redis()
    chat_id = message.chat.id

    # 1) group already has an active game
    if await store.get_active_game_id(client, chat_id) is not None:
        await message.answer(STARTGAME_CONFLICT)
        return

    # 2) group too small
    member_count = await bot.get_chat_member_count(chat_id)
    if member_count < 2:
        await message.answer(STARTGAME_TOO_SMALL)
        return

    # 3) create (capacity clamped to the group size, defaults per SPEC)
    capacity = max(CAPACITY_MIN, min(4, member_count))
    host = message.from_user
    game = Game(
        game_id=await store.allocate_game_id(client),
        chat_id=chat_id,
        host_id=host.id if host else 0,
        capacity=capacity,
        rounds=capacity * 3,  # default team_size = 3
        group_member_count=member_count,
        last_activity_ts=store.now_ts(),
    )
    if not await store.create_game(client, game):
        # lost a race with a concurrent /startgame
        await message.answer(STARTGAME_CONFLICT)
        return

    sent = await message.answer(
        setup_menu_text(game, host.full_name if host else ""),
        reply_markup=kb.main_menu_keyboard(game),
    )
    game.menu_message_id = sent.message_id
    await store.save_game(client, game)


# ---------------------------------------------------------------------------
# Setup callbacks
# ---------------------------------------------------------------------------


async def on_setup_callback(callback: CallbackQuery) -> None:
    client = await get_redis()
    message = callback.message
    if message is None or isinstance(message, InaccessibleMessage):
        await callback.answer(STALE_GAME)
        return
    chat_id = message.chat.id

    parts = (callback.data or "").split(":")
    action = parts[1] if len(parts) > 1 else ""
    arg = parts[2] if len(parts) > 2 else ""

    # Resolve the game: cancel/continue carry game_id and go stale on
    # any mismatch (a click must never hit a newly created game).
    game = await store.get_by_chat(client, chat_id)
    if action in ("cancel", "continue"):
        if game is None or arg != game.game_id:
            await callback.answer(STALE_GAME)
            return
    elif game is None:
        await callback.answer(NO_ACTIVE_GAME)
        return

    # Host-only: alert, do not edit, do not touch activity.
    user = callback.from_user
    if user is None or user.id != game.host_id:
        await callback.answer(NOT_HOST, show_alert=True)
        return

    if action != "cancel":
        await store.touch_activity(client, game)

    host_name = user.full_name

    if action == "capacity" and not arg:
        await _edit(
            message,
            CAPACITY_MENU_TITLE,
            kb.capacity_keyboard(game.group_member_count),
        )
    elif action == "capacity":
        value = _parse_int(arg)
        if value is None:
            await callback.answer(STALE_GAME)
            return
        value = max(CAPACITY_MIN, min(value, CAPACITY_MAX, game.group_member_count))
        if value < game.joined_count:
            # always 0 in Phase 1; kept for the Phase 3 lobby
            await callback.answer(CAPACITY_BELOW_JOINED)
            return
        game.capacity = value
        game.rounds = max(game.rounds, game.min_rounds)  # auto-raise
        await store.save_game(client, game)
        await _to_main_menu(message, game, host_name)

    elif action == "budget" and not arg:
        await _edit(message, BUDGET_MENU_TITLE, kb.budget_keyboard())
    elif action == "budget":
        value = _parse_int(arg)
        if value not in BUDGET_PRESETS:
            await callback.answer(STALE_GAME)
            return
        game.budget = value
        await store.save_game(client, game)
        await _to_main_menu(message, game, host_name)

    elif action == "team_size" and not arg:
        await _edit(message, TEAM_SIZE_MENU_TITLE, kb.team_size_keyboard())
    elif action == "team_size":
        value = _parse_int(arg)
        if value is None or not TEAM_SIZE_MIN <= value <= TEAM_SIZE_MAX:
            await callback.answer(STALE_GAME)
            return
        game.team_size = value
        game.rounds = max(game.rounds, game.min_rounds)  # auto-raise
        await store.save_game(client, game)
        await _to_main_menu(message, game, host_name)

    elif action == "rounds" and not arg:
        await _edit(
            message,
            ROUNDS_MENU_TITLE.format(min_rounds=fa(game.min_rounds)),
            kb.rounds_keyboard(game.min_rounds),
        )
    elif action == "rounds":
        value = _parse_int(arg)
        if value is None:
            await callback.answer(STALE_GAME)
            return
        game.rounds = max(value, game.min_rounds)  # never below the minimum
        await store.save_game(client, game)
        await _to_main_menu(message, game, host_name)

    elif action == "mode" and not arg:
        await _edit(message, MODE_MENU_TITLE, kb.mode_keyboard())
    elif action == "mode":
        if arg not in MODES:
            await callback.answer(STALE_GAME)
            return
        game.mode = arg
        await store.save_game(client, game)
        await _to_main_menu(message, game, host_name)

    elif action == "auction_type" and not arg:
        await _edit(message, AUCTION_TYPE_MENU_TITLE, kb.auction_type_keyboard())
    elif action == "auction_type":
        if arg not in AUCTION_TYPES:
            await callback.answer(STALE_GAME)
            return
        game.auction_type = arg
        await store.save_game(client, game)
        await _to_main_menu(message, game, host_name)

    elif action == "back":
        await _to_main_menu(message, game, host_name)

    elif action == "cancel":
        await store.delete_game(client, game)
        # empty markup actually removes the keyboard (None would keep it)
        await _edit(message, CANCELLED_TEXT, kb.empty_keyboard())

    elif action == "continue":
        # Phase 1 placeholder — Phase 2 replaces this handler.
        await _edit(message, CONTINUE_PLACEHOLDER)

    else:
        await callback.answer(STALE_GAME)
        return

    await callback.answer()


def create_setup_router() -> Router:
    """Fresh router per dispatcher (a Router has a single parent)."""
    router = Router(name="setup")
    router.message.register(cmd_startgame, Command("startgame"))
    router.callback_query.register(on_setup_callback, F.data.startswith("setup:"))
    return router
