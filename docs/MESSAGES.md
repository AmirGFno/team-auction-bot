# MESSAGES — منبع واحد رشته‌های فارسی

> **Single source of truth for every user-facing string.** Code reads the
> same texts from `src/strings.py`; keep both in sync (a test asserts the
> Phase 0 strings match). Persian digits are used when rendering numbers;
> English slash commands stay ASCII. Character names are always rendered
> bilingual: `لیونل مسی (Lionel Messi)`.

Legend: ✅ implemented · 🧩 planned (phase in brackets) · ⏳ TBD wording.

---

## Phase 0 ✅

### `START_TEXT` — reply to `/start` (private or group)

```
سلام! 👋 من ربات «مزایدهٔ تیمی» هستم.

در این بازی هر بازیکن با بودجهٔ خود روی شخصیت‌ها مزایده می‌زند و تیم‌اش را می‌سازد؛
در پایان، تیم‌ها امتیازدهی می‌شوند و برنده مشخص می‌شود.

▶️ برای شروع یک بازی، دستور /startgame را در گروه بزنید.
```

---

## Phase 1 ✅ — setup menu (`/startgame`)

All numbers rendered with `fa()` (Persian digits); `game_id` stays ASCII
so it can be copied.

### Command replies

| ID | Text |
|----|------|
| `STARTGAME_CONFLICT` | `این گروه هم‌اکنون یک بازی فعال دارد. برای مشاهده: /game` |
| `STARTGAME_TOO_SMALL` | `برای شروع بازی حداقل ۲ نفر در گروه لازم است.` |

### `SETUP_MENU` — the group menu (built by `setup_menu_text()`)

```
🎮 بازی جدید در حال تنظیم...

👑 سازنده: {full_name}
🆔 کد بازی: {game_id}

⚠️ فقط سازنده می‌تواند تنظیمات را تغییر دهد.
⏳ اگر تا ۵ دقیقه فعالیتی انجام نشود، بازی خودکار لغو می‌شود.

تنظیمات فعلی:
👥 ظرفیت بازیکنان: {capacity}  (حداکثر مجاز: {group_member_count})
💰 سرمایهٔ اولیه: {budget}
👤 تعداد اعضای تیم: {team_size}
🔄 راندهای مزایده: {rounds}
🏆 حالت بازی: {mode_fa}
🔨 نوع مزایده: {auction_type_fa}

حداقل راند لازم: {capacity × team_size}
```

### Callback answers & message edits

| ID | Text | Where |
|----|------|-------|
| `NOT_HOST` | `⛔ فقط سازندهٔ مسابقه می‌تواند تنظیمات را تغییر دهد.` | callback alert (`show_alert=True`) |
| `NO_ACTIVE_GAME` | `بازی فعالی وجود ندارد.` | callback answer (no game for chat) |
| `STALE_GAME` | `این بازی دیگر معتبر نیست.` | callback answer (stale/malformed `game_id`) |
| `CAPACITY_BELOW_JOINED` | `ظرفیت نمی‌تواند از تعداد بازیکنان فعلی کمتر باشد.` | callback answer |
| `CANCELLED_TEXT` | `❌ بازی لغو شد.` | message edit on `setup:cancel` (keyboard removed) |
| `CONTINUE_PLACEHOLDER` | `⏳ انتقال به مرحلهٔ بعد... (Phase 2)` | message edit on `setup:continue` |
| `SETUP_TIMEOUT_TEXT` | `⏰ مدت زمان تنظیم به پایان رسید. بازی لغو شد.` | message edit after 5 min inactivity |

### Submenu titles

| ID | Text |
|----|------|
| `CAPACITY_MENU_TITLE` | `👥 ظرفیت بازیکنان — یک عدد انتخاب کنید:` |
| `BUDGET_MENU_TITLE` | `💰 سرمایهٔ اولیه — یک مبلغ انتخاب کنید:` |
| `TEAM_SIZE_MENU_TITLE` | `👤 تعداد اعضای تیم — یک عدد انتخاب کنید:` |
| `ROUNDS_MENU_TITLE` | `🔄 راندهای مزایده (حداقل: {min_rounds})` |
| `MODE_MENU_TITLE` | `🏆 حالت بازی` |
| `AUCTION_TYPE_MENU_TITLE` | `🔨 نوع مزایده` |

### Button labels

| Label | Callback data |
|-------|---------------|
| `👥 ظرفیت بازیکنان: {n}` | `setup:capacity` |
| `💰 سرمایهٔ اولیه: {n}` | `setup:budget` |
| `👤 اعضای تیم: {n}` | `setup:team_size` |
| `🔄 راندهای مزایده: {n}` | `setup:rounds` |
| `🏆 حالت بازی: {mode_fa}` | `setup:mode` |
| `🔨 نوع مزایده: {type_fa}` | `setup:auction_type` |
| `▶️ ادامه` | `setup:continue:{game_id}` |
| `❌ لغو` | `setup:cancel:{game_id}` |
| `بازگشت` (every submenu) | `setup:back` |
| value buttons (`۲`…`۸`, presets, …) | `setup:{field}:{value}` |

### Value labels (mode / auction type)

| Key | Persian |
|-----|---------|
| `classic` | `کلاسیک` |
| `scenario` | `سناریو` |
| `random` | `تصادفی` |
| `open` | `آزاد` |
| `turn` | `نوبتی` |

> Note: an **empty** inline keyboard is sent on cancel/timeout — omitting
> `reply_markup` would leave the old buttons in place.

---

## Phase 2 🧩 — character categories

| ID | Text |
|----|------|
| `CATEGORY_REAL_PEOPLE` | `افراد واقعی` |
| `CATEGORY_FICTIONAL` | `شخصیت‌های داستانی` |
| `SELECT_ALL` | `انتخاب همه` |
| `CONTINUE` | `ادامه` |
| `POOL_TOO_SMALL` | ⏳ (continue disabled until pool ≥ rounds) |

---

## Phase 3 🧩 — lobby & scenario

| ID | Text |
|----|------|
| `BTN_JOIN` | `پیوستن` |
| `BTN_LEAVE` | `خروج` |
| `BTN_CANCEL_GAME` | `لغو بازی` |
| `BTN_SETTINGS` | `تنظیمات` |
| `BTN_START_AUCTION` | `شروع مزایده` |
| `BTN_RANDOM_SCENARIO` | `تصادفی` |
| `ALREADY_IN_GAME` | ⏳ (user already in another active game) |
| `HOST_CANNOT_LEAVE` | ⏳ (host must cancel instead) |
| `SETTINGS_LOCKED_AFTER_JOIN` | ⏳ |
| `NO_COMPATIBLE_SCENARIO` | ⏳ (block setup when none compatible) |
| `SCENARIO_RANDOM_PICKED` | ⏳ (announce classic vs scenario for Random mode) |
| `LOBBY_TIMEOUT_CANCELLED` | ⏳ (5 min no joins → auto-cancel) |

---

## Phase 4 🧩 — open auction

| ID | Text |
|----|------|
| `AUCTION_HEADER` | ⏳ (`راند n از m`) |
| `BID_INVALID_REPLY` | ⏳ (must reply to the auction message with one number) |
| `BID_TOO_LOW` | ⏳ (below min_next, with the minimum in Persian digits) |
| `BID_OVER_BUDGET` | ⏳ (exceeds remaining budget) |
| `BID_NOT_YOUR_TURN` | ⏳ (turn-based only) |
| `BID_ALREADY_HIGHEST` | ⏳ (open mode: you already hold the top bid) |
| `TEAM_FULL` | ⏳ (cannot bid, team size reached) |
| `UNSOLD` | `فروش نرفت` |
| `RESULT_WINNER` | ⏳ (winner + price announcement) |
| *rejected bids* | ephemeral reply if supported, else auto-delete after 5 s — never a group spam |

---

## Phase 5 🧩 — turn-based auction

| ID | Text |
|----|------|
| `BTN_PASS` | `انصراف` |
| `TURN_NOTICE` | ⏳ (whose turn) |
| `TURN_TIMEOUT_WARNING` | ⏳ (10 s auto-pass warning) |
| `AUTO_PASSED` | ⏳ |

---

## Phase 6/7 🧩 — end of game & scoring

| ID | Text |
|----|------|
| `NO_WINNER` | `هیچ تیمی کامل نشد. برنده‌ای اعلام نمی‌شود.` |
| `WINNER_ANNOUNCEMENT` | ⏳ |
| `INCOMPLETE_TEAMS_HEADER` | ⏳ (separate lower block) |
| `BREAKDOWN_HEADER` | ⏳ (per-player stat breakdown) |

---

## Phase 8 🧩 — helper commands

| Command | Reply |
|---------|-------|
| `/team` | ⏳ current team, bilingual names |
| `/budget` | ⏳ remaining budget (Persian digits) |
| `/stats` | ⏳ per-character stat breakdown |
| `/market` | ⏳ remaining pool / current auction summary |
| `/ranking` | ⏳ live standings |
| `/players` | ⏳ joined players list |
| `/balance` | ⏳ budgets of all players |
| `/game` | ⏳ game status: phase, round, settings |

---

## Conventions for new strings

1. Add the ID and exact Persian text here **first**, then mirror it in
   `src/strings.py`.
2. Numbers in text → Persian digits (`۱۲۳`); never hard-code a number the
   code should format.
3. Errors say what happened **and** what to do next.
4. Bilingual character names: English only inside `(…)` at end of line.
