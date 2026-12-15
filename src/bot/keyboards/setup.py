"""Inline keyboards for the /startgame setup menu (Phase 1).

Callback conventions (docs/SPEC.md §10):
- ``setup:{field}``            open a submenu (game resolved by chat_id)
- ``setup:{field}:{value}``    pick a value in that submenu
- ``setup:back``               back to the main menu
- ``setup:continue:{game_id}`` / ``setup:cancel:{game_id}`` — game_id is
  embedded so a stale click can never hit a newly created game.
"""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from src.game.models import BUDGET_PRESETS, Game
from src.strings import AUCTION_TYPE_FA, MODE_FA, fa

BACK_BUTTON = "بازگشت"


def empty_keyboard() -> InlineKeyboardMarkup:
    """An explicit empty markup — Telegram removes the keyboard only when
    one is actually sent (omitting reply_markup keeps the old one)."""
    return InlineKeyboardMarkup(inline_keyboard=[])


def _back_row(builder: InlineKeyboardBuilder) -> None:
    builder.row(InlineKeyboardButton(text=BACK_BUTTON, callback_data="setup:back"))


def main_menu_keyboard(game: Game) -> InlineKeyboardMarkup:
    """Rows 1–6 = one setting each; row 7 = [ادامه] [لغو]."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=f"👥 ظرفیت بازیکنان: {fa(game.capacity)}",
            callback_data="setup:capacity",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text=f"💰 سرمایهٔ اولیه: {fa(game.budget)}",
            callback_data="setup:budget",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text=f"👤 اعضای تیم: {fa(game.team_size)}",
            callback_data="setup:team_size",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text=f"🔄 راندهای مزایده: {fa(game.rounds)}",
            callback_data="setup:rounds",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text=f"🏆 حالت بازی: {MODE_FA[game.mode]}",
            callback_data="setup:mode",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text=f"🔨 نوع مزایده: {AUCTION_TYPE_FA[game.auction_type]}",
            callback_data="setup:auction_type",
        )
    )
    builder.row(
        InlineKeyboardButton(
            text="▶️ ادامه", callback_data=f"setup:continue:{game.game_id}"
        ),
        InlineKeyboardButton(
            text="❌ لغو", callback_data=f"setup:cancel:{game.game_id}"
        ),
    )
    return builder.as_markup()


def capacity_keyboard(group_member_count: int) -> InlineKeyboardMarkup:
    """Numbers 2..min(8, group members) + back."""
    builder = InlineKeyboardBuilder()
    max_capacity = min(8, max(2, group_member_count))
    row: list[InlineKeyboardButton] = []
    for value in range(2, max_capacity + 1):
        row.append(
            InlineKeyboardButton(
                text=fa(value), callback_data=f"setup:capacity:{value}"
            )
        )
        if len(row) == 4:
            builder.row(*row)
            row = []
    if row:
        builder.row(*row)
    _back_row(builder)
    return builder.as_markup()


def budget_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for value in BUDGET_PRESETS:
        builder.button(text=fa(value), callback_data=f"setup:budget:{value}")
    builder.adjust(3, 3)
    _back_row(builder)
    return builder.as_markup()


def team_size_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for value in range(1, 7):
        builder.button(text=fa(value), callback_data=f"setup:team_size:{value}")
    builder.adjust(3, 3)
    _back_row(builder)
    return builder.as_markup()


def rounds_keyboard(min_rounds: int) -> InlineKeyboardMarkup:
    """min, min+2, min+4, min+6, min+10 — deduped, sorted, never below min."""
    builder = InlineKeyboardBuilder()
    values = sorted(
        {min_rounds, min_rounds + 2, min_rounds + 4, min_rounds + 6, min_rounds + 10}
    )
    for value in values:
        builder.button(text=fa(value), callback_data=f"setup:rounds:{value}")
    builder.adjust(3, 2)
    _back_row(builder)
    return builder.as_markup()


def mode_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🏆 کلاسیک", callback_data="setup:mode:classic")
    builder.button(text="🎲 سناریو", callback_data="setup:mode:scenario")
    builder.button(text="🎯 تصادفی", callback_data="setup:mode:random")
    builder.adjust(3)
    _back_row(builder)
    return builder.as_markup()


def auction_type_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🔨 آزاد", callback_data="setup:auction_type:open")
    builder.button(text="🔢 نوبتی", callback_data="setup:auction_type:turn")
    builder.adjust(2)
    _back_row(builder)
    return builder.as_markup()
