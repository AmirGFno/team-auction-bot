"""Phase 1 tests: /startgame + interactive setup menu (docs/SPEC.md §10).

Handlers are exercised directly with stub Telegram objects against a
fakeredis client — the same pattern as Phase 0's dispatcher tests.
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.bot.handlers import startgame
from src.game import store
from src.game.models import SETUP_INACTIVITY_SECONDS
from src.main import cleanup_expired_setup
from src.strings import (
    CANCELLED_TEXT,
    CONTINUE_PLACEHOLDER,
    MODE_FA,
    NO_ACTIVE_GAME,
    NOT_HOST,
    SETUP_TIMEOUT_TEXT,
    STALE_GAME,
    STARTGAME_CONFLICT,
    STARTGAME_TOO_SMALL,
)

MENU_MESSAGE_ID = 10_001  # first StubMessage.answer() id


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------


class StubUser:
    def __init__(self, user_id: int, full_name: str = "کاربر تست"):
        self.id = user_id
        self.full_name = full_name
        self.first_name = full_name
        self.last_name = None


class StubMessage:
    """/startgame invocation: records answers."""

    def __init__(self, chat_id: int = 100, user_id: int = 1):
        self.chat = SimpleNamespace(id=chat_id, type="group")
        self.from_user = StubUser(user_id)
        self.answers: list[tuple[str, object]] = []

    async def answer(self, text: str, reply_markup=None, **kwargs):
        self.answers.append((text, reply_markup))
        return SimpleNamespace(message_id=10_000 + len(self.answers))


class StubMenuMessage:
    """callback.message: records edits (reply_markup=None ⇔ keep keyboard)."""

    def __init__(self, chat_id: int = 100):
        self.chat = SimpleNamespace(id=chat_id, type="group")
        self.edits: list[tuple[str, object]] = []

    async def edit_text(self, text: str, reply_markup=None, **kwargs):
        self.edits.append((text, reply_markup))


class StubCallback:
    def __init__(self, data: str, user_id: int = 1, chat_id: int = 100):
        self.data = data
        self.from_user = StubUser(user_id)
        self.message = StubMenuMessage(chat_id)
        self.answers: list[tuple[str | None, bool]] = []

    async def answer(self, text: str | None = None, show_alert: bool = False, **kwargs):
        self.answers.append((text, show_alert))


class StubBot:
    def __init__(self, member_count: int = 4):
        self.member_count = member_count
        self.edits: list[tuple[int, int, str, object]] = []

    async def get_chat_member_count(self, chat_id: int) -> int:
        return self.member_count

    async def edit_message_text(
        self, chat_id: int, message_id: int, text: str, reply_markup=None, **kwargs
    ):
        self.edits.append((chat_id, message_id, text, reply_markup))


def callback_datas(markup) -> list[str]:
    return [button.callback_data for row in markup.inline_keyboard for button in row]


# ---------------------------------------------------------------------------
# Fixtures & helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def redis(monkeypatch, redis_client):
    monkeypatch.setattr(startgame, "get_redis", AsyncMock(return_value=redis_client))
    return redis_client


async def start_game(bot: StubBot, chat_id: int = 100, user_id: int = 1) -> StubMessage:
    message = StubMessage(chat_id, user_id)
    await startgame.cmd_startgame(message, bot)
    return message


async def click(data: str, user_id: int = 1, chat_id: int = 100) -> StubCallback:
    callback = StubCallback(data, user_id=user_id, chat_id=chat_id)
    await startgame.on_setup_callback(callback)
    return callback


async def current_game(redis) -> store.Game | None:
    game_id = await store.get_active_game_id(redis, 100)
    if game_id is None:
        return None
    return await store.get_game(redis, game_id)


# ---------------------------------------------------------------------------
# /startgame preconditions & creation
# ---------------------------------------------------------------------------


async def test_startgame_creates_game(redis):
    bot = StubBot(member_count=5)
    message = await start_game(bot)

    game_id = await store.get_active_game_id(redis, 100)
    assert game_id is not None
    game = await store.get_game(redis, game_id)
    assert game is not None
    assert game.state == "configuring"
    assert game.host_id == 1
    assert game.chat_id == 100
    assert game.last_activity_ts > 0
    # defaults: capacity clamped to group (5 → 4), budget/team/rounds
    assert game.capacity == 4
    assert game.budget == 1000
    assert game.team_size == 3
    assert game.rounds == 12
    assert game.mode == "classic"
    assert game.auction_type == "open"
    assert game.group_member_count == 5

    text, markup = message.answers[0]
    assert "🎮 بازی جدید در حال تنظیم" in text
    assert f"🆔 کد بازی: {game_id}" in text
    assert "👥 ظرفیت بازیکنان: ۴  (حداکثر مجاز: ۵)" in text
    assert markup is not None
    datas = callback_datas(markup)
    assert f"setup:continue:{game_id}" in datas
    assert f"setup:cancel:{game_id}" in datas


async def test_startgame_blocked_when_active(redis):
    bot = StubBot()
    await start_game(bot)
    game_id = await store.get_active_game_id(redis, 100)

    second = await start_game(bot)
    assert second.answers[0][0] == STARTGAME_CONFLICT

    # still exactly one game
    keys = [key async for key in redis.scan_iter(match="game:*")]
    assert len(keys) == 1
    assert await store.get_active_game_id(redis, 100) == game_id


async def test_startgame_blocked_when_group_too_small(redis):
    bot = StubBot(member_count=1)
    message = await start_game(bot)
    assert message.answers[0][0] == STARTGAME_TOO_SMALL
    assert await store.get_active_game_id(redis, 100) is None


# ---------------------------------------------------------------------------
# Host-only enforcement
# ---------------------------------------------------------------------------


async def test_non_host_button_rejected(redis):
    bot = StubBot()
    await start_game(bot)
    game = await current_game(redis)
    # freeze activity so we can prove a non-host press changes nothing
    await redis.hset(store.game_key(game.game_id), "last_activity_ts", "100")

    callback = await click("setup:budget", user_id=999)

    text, show_alert = callback.answers[-1]
    assert text == NOT_HOST
    assert show_alert is True
    assert callback.message.edits == []  # menu untouched
    refreshed = await store.get_game(redis, game.game_id)
    assert refreshed.budget == 1000
    assert refreshed.last_activity_ts == 100  # activity not touched


async def test_submenu_callback_without_game(redis):
    callback = await click("setup:capacity")
    assert callback.answers[-1][0] == NO_ACTIVE_GAME


# ---------------------------------------------------------------------------
# Settings behavior
# ---------------------------------------------------------------------------


async def test_capacity_clamped_to_group(redis):
    bot = StubBot(member_count=3)
    await start_game(bot)
    game = await current_game(redis)
    assert game.capacity == 3  # min(4, 3)

    # submenu offers 2..3 only — no 4
    callback = await click("setup:capacity")
    title, markup = callback.message.edits[-1]
    assert title.startswith("👥 ظرفیت بازیکنان")
    offered = [
        data.split(":")[-1]
        for data in callback_datas(markup)
        if data.startswith("setup:capacity:")
    ]
    assert offered == ["2", "3"]

    # even a crafted callback cannot exceed the group size
    await click("setup:capacity:4")
    game = await current_game(redis)
    assert game.capacity == 3
    assert game.capacity <= game.group_member_count


async def test_team_size_auto_raises_rounds(redis):
    bot = StubBot()  # capacity 4, rounds 12
    await start_game(bot)
    await click("setup:team_size:5")
    game = await current_game(redis)
    assert game.team_size == 5
    assert game.rounds == 20  # auto-raised 4 × 5


async def test_capacity_auto_raises_rounds(redis):
    bot = StubBot(member_count=6)  # so capacity 6 is allowed
    await start_game(bot)
    await click("setup:capacity:6")
    game = await current_game(redis)
    assert game.capacity == 6
    assert game.rounds == 18  # auto-raised 6 × 3


async def test_rounds_cannot_below_minimum(redis):
    bot = StubBot()  # capacity 4
    await start_game(bot)
    await click("setup:team_size:5")  # min rounds becomes 20

    callback = await click("setup:rounds")
    title, markup = callback.message.edits[-1]
    assert "حداقل: ۲۰" in title
    offered = [
        int(data.split(":")[-1])
        for data in callback_datas(markup)
        if data.startswith("setup:rounds:")
    ]
    assert offered, "rounds submenu must offer values"
    assert min(offered) >= 4 * 5
    assert offered == sorted(set(offered))  # deduped + sorted

    # a crafted value below the minimum is clamped up
    await click("setup:rounds:7")
    game = await current_game(redis)
    assert game.rounds == 20


async def test_mode_and_auction_type_persist(redis):
    bot = StubBot()
    await start_game(bot)

    callback = await click("setup:mode:scenario")
    game = await current_game(redis)
    assert game.mode == "scenario"
    text, markup = callback.message.edits[-1]
    assert MODE_FA["scenario"] in text  # menu shows سناریو
    labels = [button.text for row in markup.inline_keyboard for button in row]
    assert any("سناریو" in label for label in labels)

    callback = await click("setup:auction_type:turn")
    game = await current_game(redis)
    assert game.auction_type == "turn"
    text, _ = callback.message.edits[-1]
    assert "نوبتی" in text


async def test_cancel_deletes_game(redis):
    bot = StubBot()
    await start_game(bot)
    game = await current_game(redis)

    callback = await click(f"setup:cancel:{game.game_id}")

    assert await store.get_active_game_id(redis, 100) is None
    assert not await redis.exists(store.game_key(game.game_id))
    text, markup = callback.message.edits[-1]
    assert text == CANCELLED_TEXT
    assert markup is not None and markup.inline_keyboard == []  # keyboard removed


async def test_continue_is_phase1_placeholder(redis):
    bot = StubBot()
    await start_game(bot)
    game = await current_game(redis)

    callback = await click(f"setup:continue:{game.game_id}")

    text, _ = callback.message.edits[-1]
    assert text == CONTINUE_PLACEHOLDER
    # state unchanged — Phase 2 takes over from here
    assert (await current_game(redis)).state == "configuring"


async def test_callback_on_stale_game(redis):
    bot = StubBot()
    await start_game(bot)
    game = await current_game(redis)

    # wrong game_id while the game still exists
    callback = await click("setup:cancel:SOMEOTHER")
    assert callback.answers[-1][0] == STALE_GAME
    assert (await current_game(redis)) is not None  # nothing deleted

    # game gone entirely (e.g. cancelled elsewhere), click still arrives
    await store.delete_game(redis, game)
    callback = await click(f"setup:cancel:{game.game_id}")
    assert callback.answers[-1][0] == STALE_GAME


# ---------------------------------------------------------------------------
# Persistence & inactivity sweep
# ---------------------------------------------------------------------------


async def test_menu_message_id_persisted(redis):
    bot = StubBot()
    await start_game(bot)
    game = await current_game(redis)
    assert game.menu_message_id == MENU_MESSAGE_ID


async def test_inactivity_cleanup(redis):
    bot = StubBot()
    await start_game(bot)
    game = await current_game(redis)
    expired_ts = int(time.time()) - (SETUP_INACTIVITY_SECONDS + 1)
    await redis.hset(store.game_key(game.game_id), "last_activity_ts", str(expired_ts))

    removed = await cleanup_expired_setup(bot, redis)

    assert removed == 1
    assert not await redis.exists(store.game_key(game.game_id))
    assert await store.get_active_game_id(redis, 100) is None
    chat_id, message_id, text, markup = bot.edits[-1]
    assert chat_id == 100
    assert message_id == MENU_MESSAGE_ID
    assert text == SETUP_TIMEOUT_TEXT
    assert markup is not None and markup.inline_keyboard == []


async def test_inactivity_cleanup_ignores_active_config(redis):
    bot = StubBot()
    await start_game(bot)
    game = await current_game(redis)
    # fresh last_activity_ts (just set by /startgame) → untouched

    removed = await cleanup_expired_setup(bot, redis)

    assert removed == 0
    assert await redis.exists(store.game_key(game.game_id))
    assert await store.get_active_game_id(redis, 100) == game.game_id
    assert bot.edits == []
