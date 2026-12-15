"""Persian user-facing strings — code side of the single source of truth.

Keep in sync with docs/MESSAGES.md, which documents every string and the
phase that introduces it. Never render user-facing text inline in handlers.
"""

from __future__ import annotations

from src.game.models import Game

# ---------------------------------------------------------------------------
# Helpers (numbers are rendered with Persian digits, stored as ints)
# ---------------------------------------------------------------------------

_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa(value: int | str) -> str:
    """Render a number (or digit string) with Persian digits."""
    return str(value).translate(_FA_DIGITS)


# docs/MESSAGES.md → labels (Phase 1)
MODE_FA = {"classic": "کلاسیک", "scenario": "سناریو", "random": "تصادفی"}
AUCTION_TYPE_FA = {"open": "آزاد", "turn": "نوبتی"}

# docs/MESSAGES.md → START_TEXT (Phase 0)
START_TEXT = """سلام! 👋 من ربات «مزایدهٔ تیمی» هستم.

در این بازی هر بازیکن با بودجهٔ خود روی شخصیت‌ها مزایده می‌زند و تیم‌اش را می‌سازد؛
در پایان، تیم‌ها امتیازدهی می‌شوند و برنده مشخص می‌شود.

▶️ برای شروع یک بازی، دستور /startgame را در گروه بزنید."""

# ---------------------------------------------------------------------------
# Phase 1 — /startgame + setup menu
# ---------------------------------------------------------------------------

# docs/MESSAGES.md → STARTGAME_CONFLICT
STARTGAME_CONFLICT = "این گروه هم‌اکنون یک بازی فعال دارد. برای مشاهده: /game"

# docs/MESSAGES.md → STARTGAME_TOO_SMALL
STARTGAME_TOO_SMALL = "برای شروع بازی حداقل ۲ نفر در گروه لازم است."

# docs/MESSAGES.md → NOT_HOST (callback alert)
NOT_HOST = "⛔ فقط سازندهٔ مسابقه می‌تواند تنظیمات را تغییر دهد."

# docs/MESSAGES.md → NO_ACTIVE_GAME
NO_ACTIVE_GAME = "بازی فعالی وجود ندارد."

# docs/MESSAGES.md → STALE_GAME
STALE_GAME = "این بازی دیگر معتبر نیست."

# docs/MESSAGES.md → CAPACITY_BELOW_JOINED
CAPACITY_BELOW_JOINED = "ظرفیت نمی‌تواند از تعداد بازیکنان فعلی کمتر باشد."

# docs/MESSAGES.md → CANCELLED_TEXT
CANCELLED_TEXT = "❌ بازی لغو شد."

# docs/MESSAGES.md → CONTINUE_PLACEHOLDER (Phase 2 replaces this)
CONTINUE_PLACEHOLDER = "⏳ انتقال به مرحلهٔ بعد... (Phase 2)"

# docs/MESSAGES.md → SETUP_TIMEOUT_TEXT
SETUP_TIMEOUT_TEXT = "⏰ مدت زمان تنظیم به پایان رسید. بازی لغو شد."

# docs/MESSAGES.md → submenu titles (Phase 1)
CAPACITY_MENU_TITLE = "👥 ظرفیت بازیکنان — یک عدد انتخاب کنید:"
BUDGET_MENU_TITLE = "💰 سرمایهٔ اولیه — یک مبلغ انتخاب کنید:"
TEAM_SIZE_MENU_TITLE = "👤 تعداد اعضای تیم — یک عدد انتخاب کنید:"
ROUNDS_MENU_TITLE = "🔄 راندهای مزایده (حداقل: {min_rounds})"
MODE_MENU_TITLE = "🏆 حالت بازی"
AUCTION_TYPE_MENU_TITLE = "🔨 نوع مزایده"


def setup_menu_text(game: Game, host_name: str) -> str:
    """The setup menu body — docs/MESSAGES.md → SETUP_MENU (Phase 1)."""
    return (
        "🎮 بازی جدید در حال تنظیم...\n"
        "\n"
        f"👑 سازنده: {host_name}\n"
        f"🆔 کد بازی: {game.game_id}\n"
        "\n"
        "⚠️ فقط سازنده می‌تواند تنظیمات را تغییر دهد.\n"
        "⏳ اگر تا ۵ دقیقه فعالیتی انجام نشود، بازی خودکار لغو می‌شود.\n"
        "\n"
        "تنظیمات فعلی:\n"
        f"👥 ظرفیت بازیکنان: {fa(game.capacity)}  "
        f"(حداکثر مجاز: {fa(game.group_member_count)})\n"
        f"💰 سرمایهٔ اولیه: {fa(game.budget)}\n"
        f"👤 تعداد اعضای تیم: {fa(game.team_size)}\n"
        f"🔄 راندهای مزایده: {fa(game.rounds)}\n"
        f"🏆 حالت بازی: {MODE_FA[game.mode]}\n"
        f"🔨 نوع مزایده: {AUCTION_TYPE_FA[game.auction_type]}\n"
        "\n"
        f"حداقل راند لازم: {fa(game.min_rounds)}"
    )
