"""Persian user-facing strings — code side of the single source of truth.

Keep in sync with docs/MESSAGES.md, which documents every string and the
phase that introduces it. Never render user-facing text inline in handlers.
"""

from __future__ import annotations

# docs/MESSAGES.md → START_TEXT (Phase 0)
START_TEXT = """سلام! 👋 من ربات «مزایدهٔ تیمی» هستم.

در این بازی هر بازیکن با بودجهٔ خود روی شخصیت‌ها مزایده می‌زند و تیم‌اش را می‌سازد؛
در پایان، تیم‌ها امتیازدهی می‌شوند و برنده مشخص می‌شود.

▶️ برای شروع یک بازی، دستور /startgame را در گروه بزنید."""
