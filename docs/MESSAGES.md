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

## Phase 1 🧩 — setup menu

| ID | Text |
|----|------|
| `NOT_HOST` | `فقط سازنده می‌تواند تنظیمات را تغییر دهد.` |
| `SETUP_MENU_TITLE` | ⏳ (settings screen title) |
| `SETTINGS_CAPACITY` | `ظرفیت بازیکنان` |
| `SETTINGS_BUDGET` | `سرمایهٔ اولیه` |
| `SETTINGS_TEAM_SIZE` | `تعداد اعضای تیم` |
| `SETTINGS_ROUNDS` | `راندهای مزایده` |
| `SETTINGS_MODE` | `حالت بازی` |
| `SETTINGS_AUCTION_TYPE` | `نوع مزایده` |
| `MODE_CLASSIC` | `کلاسیک` |
| `MODE_SCENARIO` | `سناریو` |
| `MODE_RANDOM` | `تصادفی` |
| `AUCTION_OPEN` | `آزاد` |
| `AUCTION_TURN` | `نوبتی` |
| `CAPACITY_BELOW_JOINED` | ⏳ (reject lowering capacity below joined count) |
| `ROUNDS_AUTO_RAISED` | ⏳ (notify auto-raise to players × team size) |
| `HOST_INACTIVITY_CANCELLED` | ⏳ (setup auto-cancelled after 5 min) |
| `NEED_2_MEMBERS` | ⏳ (group must have ≥ 2 members) |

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
