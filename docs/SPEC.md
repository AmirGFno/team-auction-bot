# SPEC — Auction Bot (Persian Telegram Group Game)

> Single authoritative specification, condensed from the design notes.
> Companion docs: [GAMEPLAY.md](GAMEPLAY.md) (scoring formulas),
> [MESSAGES.md](MESSAGES.md) (all Persian strings — source of truth).

## 1. Overview

A Persian-language Telegram **group** game bot: players bid (in-game
currency) on characters, build teams, and the highest-scoring team wins.
The bot runs **entirely on GitHub Actions** — no VPS, no webhook (GitHub
cannot receive inbound HTTP), so it uses aiogram **long polling**.

Hard principles:

1. **Stateless, short-lived process.** Everything durable lives in Redis
   (game state, FSM, timers, update offset) or PostgreSQL (archive,
   ranking). The process may die at any moment without data loss.
2. **Timers are unix timestamps in Redis**, never in-process asyncio
   tasks alone. In-process tasks are only schedulers for persisted
   deadlines; on startup all deadlines are re-read and re-scheduled.
3. **All user-facing text is Persian**; slash commands stay ASCII.
4. **No secrets in code or logs** — config comes from env/GitHub Secrets.

## 2. Execution Architecture

Two workflow files, because GitHub **rejects a workflow that listens to
itself**: a `on.workflow_run.workflows` entry naming the workflow's own
name fails validation with *"Workflow 'Bot Runner' cannot listen to
itself"* and marks the **whole file invalid** — every event, even manual
dispatch, then dies with `startup_failure / workflow file issue`.

- `.github/workflows/bot-runner.yml` — name **`Bot Runner`** (the
  contract name; `bot-chain.yml` matches on it), holds the bot jobs.
- `.github/workflows/bot-chain.yml` — name `Bot Chain`, listens for
  completed `Bot Runner` runs and dispatches the next run.

### Self-trigger chain

```text
 manual start
 workflow_dispatch ──┐          bot-chain.yml ("Bot Chain")
                     │          on: workflow_run → ["Bot Runner"]
                     ▼                          │ completed, main
             ┌────────────────────────────────┐│
             │  run: "Bot Runner"             ││ guard: skip if a
             │  job cleanup (continue-on-error)││ run is already
             │    ──► job bot                 ││ queued/in progress
             │  step "Run bot": timeout 340   ││
             │  job cap: timeout 350 (< 6 h)  ││
             └──────────────┬─────────────────┘│
                            │ completed         ▼
                            └──────────► gh workflow run bot-runner.yml
                                         with CHAIN_TOKEN (PAT),
                                         ~1–3 min gap
                                         ──► next run: "Bot Runner" ──► …
```

- Every **completed** run of `Bot Runner` on `main` — success, failure,
  or step timeout alike — makes **`Bot Chain` dispatch the next run**
  (~10–30 s for the check + dispatch, plus the ~1–3 min queue gap). The
  chain is self-perpetuating: **~5 h 40 m of bot uptime** (the
  340-minute step cap), then the restart gap, repeating.
- **The dispatch uses the `CHAIN_TOKEN` secret (fine-grained PAT:
  this repository, Actions: Read and write), never `github.token`.**
  Two GitHub platform rules require it:
  1. a run started by a `GITHUB_TOKEN` dispatch never fires
     `workflow_run` listeners afterwards (recursion guard,
     community discussion #48748) — the chain would dead-end after
     exactly **one** hop;
  2. `workflow_run` chains are capped at **three levels** — each
     `dispatch` starts a fresh depth sequence, so a PAT-dispatched
     loop never hits the cap.
  The PAT is not the repository token, so its runs do trigger
  listeners. `Bot Chain` fails loudly (annotation error) if the
  secret is missing; a PAT expires after at most 1 year — renewing it
  is the only periodic maintenance (a broken chain is recovered by
  one manual dispatch after renewal).
- **Active-run guard in `Bot Chain`**: if a `Bot Runner` run is already
  queued or in progress (e.g. a manual dispatch cancelled an in-flight
  run), the hop is skipped — that active run re-triggers the chain when
  *it* completes. Without the guard, each completion would dispatch a
  run that cancels the active one, looping cancellations forever.
- **During this gap, Telegram queues updates.** Auction timers are unix
  timestamps in Redis; expired auctions are resolved on next startup
  (that resolution lands with Phase 4 — see the warning below).
- **No `schedule` trigger, on purpose.** A cron firing mid-cycle would
  cancel a healthy running bot (`cancel-in-progress: true`) and race
  chain-triggered runs — ~1–3 min of needless downtime every 12 h on a
  healthy chain. The `workflow_run` chain is reliable enough on its own.
- `workflow_dispatch` on `Bot Runner` — manual start (README button:
  Actions → Bot Runner → Run workflow); the first run after adding
  secrets, and the chain-recovery fallback. `Bot Chain` hits the same
  event for every hop. **If the chain breaks** (e.g. `Bot Chain` was
  disabled or failed), trigger once manually — the chain resumes
  automatically from that run's completion.
- `concurrency: { group: bot-runner, cancel-in-progress: true }` — one
  live run at a time; a **newly** triggered run (a `Bot Chain` dispatch
  after a completed run — guarded so it never fires while a run is
  active — or a manual dispatch) never interrupts a healthy chain by
  surprise. The bot exits gracefully on SIGINT if a dispatch does cancel
  it, and the next run resumes from the Redis offset. Chain-triggered
  runs never overlap: each starts only after the previous one completed.
- Timeouts: the bot **step** has `timeout-minutes: 340` — a 10-minute
  buffer under the **job** cap of `timeout-minutes: 350` (itself under
  GitHub's 6-hour job limit). The step is killed first, leaving the job
  time to tear down and report before the chain re-triggers.
- Two jobs, in order:
  1. **cleanup** (`continue-on-error: true`) — `python scripts/cleanup.py`
     removes expired lobby/setup entries; a cleanup failure never
     blocks the bot (it counts as success for `needs`).
  2. **bot** (`needs: cleanup`, `permissions: { contents: read,
     actions: read }`) — `python -m src.main`, long polling.
- Production dependencies come from GitHub Secrets (§4).

> ⚠️ **Phase 4 (timer recovery) is required before production.** The
> chain restarts the process every ~5 h 40 m. Phase 0 only *logs* Redis
> deadlines on startup; until Phase 4 resolves past `auction_end_ts`
> values and schedules future ones (plus lobby/host-inactivity timers),
> a restart in the middle of an auction would stall that round. Do not
> run real games until Phase 4 lands.

Stateless-run guarantees:

- `update_offset` is loaded from Redis at start and saved after **every**
  update → consecutive runs resume without re-processing (verified by
  `tests/test_polling.py`).
- On startup the bot scans Redis for `auction_end_ts` values:
  past → resolve immediately; future → schedule an asyncio task
  (Phase 4; Phase 0 logs them as a stub). Lobby and host-inactivity
  deadlines are rescheduled the same way.
- FSM state uses aiogram `RedisStorage` with a 2 h TTL as a safety net.

## 3. Repository layout

```
.github/workflows/bot-runner.yml   # self-trigger chain, manual dispatch (cleanup → bot)
docs/SPEC.md                      # this file
docs/GAMEPLAY.md                  # scoring formulas (TBD sections marked)
docs/MESSAGES.md                  # all Persian strings, single source of truth
src/main.py                       # entry: polling, recovery, sweeps, shutdown
src/config.py                     # pydantic-settings (env / .env)
src/strings.py                    # Persian strings (mirrors MESSAGES.md)
src/bot/dispatcher.py             # dispatcher wiring
src/bot/handlers/startgame.py     # /startgame + setup callbacks (Phase 1)
src/bot/keyboards/setup.py        # setup-menu inline keyboards
src/game/models.py                # Game schema + Redis serialization
src/game/store.py                 # game/group-index CRUD
src/db/redis.py                   # redis client, offset, idempotency, scans
src/db/postgres.py                # async engine/session (archive in Phase 9)
scripts/cleanup.py                # expired lobby/setup entry removal
tests/                            # pytest + pytest-asyncio + fakeredis
Dockerfile, docker-compose.yml    # local dev only
requirements.txt, .env.example, README.md
```

## 4. Configuration

| Env var         | Required | Notes                                    |
|-----------------|----------|------------------------------------------|
| `BOT_TOKEN`     | yes      | from @BotFather                          |
| `REDIS_URL`     | yes      | `rediss://…` Upstash or `redis://…` local|
| `DATABASE_URL`  | yes      | `postgresql+asyncpg://…`                 |
| `ADMIN_IDS`     | no       | comma-separated Telegram user ids        |
| `LOG_LEVEL`     | no       | default `INFO`                           |
| `POLLING_TIMEOUT`| no       | getUpdates long-poll seconds, default 30 |

Secrets are `SecretStr` in code; logs never contain them. Local `.env`
via `.env.example`.

CI-only (never read by the app): **`CHAIN_TOKEN`** — repository secret
holding the fine-grained PAT that `bot-chain.yml` uses to dispatch the
next `Bot Runner` run (see §2). Not an application setting.

## 5. Persian UI constraints

- All user-facing strings: Persian, defined only in `src/strings.py` and
  documented in `docs/MESSAGES.md` (single source of truth).
- Slash commands ASCII: `/startgame /join /leave /team /budget /stats
  /market /ranking /players /balance /game /cancelgame`.
- Character names bilingual: `لیونل مسی (Lionel Messi)` — English inside
  parentheses at end of line (RTL safety).
- Numbers rendered with Persian digits; parsed/stored as integers.
  Normalize input: `۳۰۰`, `٣٠٠`, `300` → `300`.
- All inline-keyboard labels Persian; all error messages Persian and
  precise.
- Rejected bids: ephemeral reply if Telegram supports it, otherwise
  auto-delete after 5 s — never spam the group.

## 6. Redis key conventions

| Key                      | Type  | Purpose                                    |
|--------------------------|-------|--------------------------------------------|
| `tg:update_offset`       | STRING| next getUpdates offset                     |
| `tg:processed_updates`   | ZSET  | idempotency ledger, score=update_id, last 5 000 |
| `group:{chat_id}:active_game` | STRING | game_id of the group's active game (claimed with SET NX on create) |
| `game:{game_id}`         | HASH  | one game record (fields grow per phase; schema in `src/game/models.py`) |
| `game:active`            | SET   | reserved auxiliary index — not written in Phase 1; `scripts/cleanup.py` maintains it for Phase 3+ |
| `user:game:{user_id}`    | STRING| the game a user is in (global uniqueness; Phase 3) |
| aiogram FSM keys         | —     | RedisStorage, TTL 7 200 s                  |

Game-hash fields (Phase 1 — see `src/game/models.py` for the authoritative
schema; later phases extend):

- `state` ∈ `configuring | lobby | auction | finished`
  (Phase 1: `configuring`)
- `host_id`, `chat_id`, `players` (JSON array, join order; empty in
  Phase 1)
- settings: `capacity`, `budget`, `team_size`, `rounds`,
  `mode` (`classic|scenario|random`), `auction_type` (`open|turn`)
- `group_member_count` (snapshot at `/startgame`),
  `menu_message_id` (so timeouts can edit the menu), 
  `last_activity_ts` (unix seconds — the 5-minute setup deadline)
- Phase 4 adds `auction_end_ts` (unix seconds, absent = no timer)

Inactivity ownership: **configuring**-state games are swept by the bot
itself (startup recovery + a 60 s background loop in `src/main.py`);
`scripts/cleanup.py` keeps its Phase 0 `phase`-based rules for the
Phase 3+ lobby/setup entries it was built for; `auction` deadlines
belong to the bot (Phase 4).

## 7. Update processing

```
offset = load(tg:update_offset)            # None on first run
loop:
  updates = getUpdates(offset, timeout=30, allowed_updates=used_types)
  for u in updates:
    if u.update_id in ledger: skip         # idempotency
    else: feed to dispatcher (errors logged, loop survives)
          add u.update_id to ledger        # prune to last 5 000
    offset = u.update_id + 1
    save(tg:update_offset, offset)         # after EVERY update
```

Ordering (feed → ledger → offset) prefers **at-least-once**: a crash in
the tiny window may re-deliver an update, but never drops one; handlers
must therefore be idempotent (set-like state in Redis makes them so).

Flood control: `TelegramRetryAfter` → sleep `retry_after`;
network errors → log + 3 s backoff; `TelegramUnauthorizedError` → fatal
(log points at GitHub Secrets). A crashing handler never kills polling.

## 8. Startup sequence

1. Load settings, configure logging.
2. Connect Redis (ping) — hard fail if unreachable.
3. **Recovery:** scan `game:*` for `auction_end_ts` (Phase 0: log;
   Phase 4: past → resolve now, future → schedule task; then lobby and
   host-inactivity deadlines).
4. Ping PostgreSQL — warn + continue degraded if unreachable.
5. Build Bot + Dispatcher (RedisStorage FSM).
6. **Setup sweep:** cancel `configuring` games whose
   `last_activity_ts + 300` has passed (delete record + group index,
   edit the menu to the timeout text). A background loop repeats this
   every 60 s while polling.
7. Install SIGINT/SIGTERM handlers → graceful stop.
8. Poll with persisted offset.

## 9. Shutdown sequence

Signal → cancel in-flight getUpdates → (offset already durable per
update) → `emit_shutdown` → close bot session → close Redis → dispose
PostgreSQL pool → exit 0.

## 10. Game rules summary (authoritative)

Full text lives in the design notes; phases implement it in order. Key
invariants:

### Setup menu (`/startgame`, Phase 1 ✅)

Preconditions, in order (reply in Persian, do not start on failure):

1. `group:{chat_id}:active_game` exists → conflict message
   («این گروه هم‌اکنون یک بازی فعال دارد…»).
2. `get_chat_member_count < 2` → «برای شروع بازی حداقل ۲ نفر…».
3. Otherwise create the game and post the setup menu.

**Not checked here:** "user already in another game" — that belongs to
`/join` (Phase 3); a host may run games in several groups.

- Game id: 4-char base32 (e.g. `7F3A`); group index claimed with
  SET NX so a concurrent `/startgame` loses cleanly.
- Defaults: capacity `max(2, min(4, members))`, budget 1000, team size
  3, rounds = capacity × team_size, mode `classic`, auction `open`.
- The menu lives **in the group**; only the **host's** presses are
  accepted — anyone else gets the `⛔ …` alert (no edit, no activity
  refresh). Callbacks resolve the game by chat_id; `cancel`/`continue`
  embed `game_id` so stale clicks can never hit a new game
  (stale → «این بازی دیگر معتبر نیست.»).
- Submenus edit the same message; every submenu has «بازگشت».
  Presets only in Phase 1 (no free-text input).
- Capacity: buttons 2..min(8, members), clamped on selection;
  team-size/capacity changes **auto-raise** `rounds` to
  capacity × team_size (host sees the new value on the menu).
  Rounds submenu never offers below the minimum; crafted values clamp
  up. Capacity below joined count is rejected (kept for Phase 3).
- Mode `scenario`/`random` is only stored in Phase 1 — scenario
  selection arrives in Phase 2/3.
- `setup:cancel` deletes game + group index, edits to «❌ بازی لغو شد.»
  and removes the keyboard (an **empty** markup — omitting it would
  keep the buttons). `setup:continue` is a Phase 2 placeholder edit;
  state stays `configuring`.
- **Inactivity:** `last_activity_ts` refreshes on every host press; the
  deadline is a Redis timestamp, swept by the bot at startup and every
  60 s (never an asyncio task) → menu edited to the timeout text.

### Categories (Phase 2)
- Two-level menu (Real People / Fictional → subcategories with counts),
  multi-select, select-all per group and global; Continue disabled until
  `pool_size ≥ auction_rounds`; pool = union, deduped.

### Scenario (Phase 3, if scenario/random)
- Random mode: pick classic/scenario randomly, announce. Scenario mode:
  filter `scenarios.json` by pool compatibility; none → block with
  message; else show 3 random + «تصادفی»; pick → lock.
  Scenario = {id, title_fa, description_fa, weights, compatible_categories}.

### Lobby (Phase 3)
- After «ادامه»: settings + joined players; buttons پیوستن/خروج
  (non-host), لغو بازی + تنظیمات (host, until first join).
- One active game per user (global check); start button active only at
  full capacity; 5 min no-join → auto-cancel; host can't leave (must
  cancel); leave reopens capacity.

### Auction (Phases 4–5)
- Pool shuffled once; one character per round; pin new auction message,
  unpin previous. Shows round n/total, bilingual name, base price,
  current bid, highest bidder, time left.
- Bids = **reply to the active auction message with a number only**
  (no `/bid`). Validate: reply id, membership, team not full, exactly one
  integer, `bid ≥ min_next` (first ≥ base; later ≥ current +
  max(10, ceil(0.05 × current))), ≤ remaining budget, open: not already
  highest bidder; turn: current holder & not passed.
- Open: 30 s timer, extended per valid bid, 90 s hard cap; timeout →
  highest bidder wins / Unsold; highest bid locked (cannot retract).
- Turn-based: join order; raise or «انصراف»/pass (permanent for this
  character); auto-pass on timeout with 10 s warning; one player left +
  ≥1 bid → winner; all pass before any bid → Unsold.
- Winner: character to team, budget deducted. Unsold: character leaves
  the game permanently. Result → next round after 3 s. All teams full →
  early end.

### End (Phases 6–7)
- No complete team → «هیچ تیمی کامل نشد. برنده‌ای اعلام نمی‌شود.»
- Incomplete teams ranked separately, lower.
- Classic: Σ weighted stats + synergy (see GAMEPLAY.md); Scenario:
  Σ(feature × weight). Tie-breakers in GAMEPLAY.md. Per-player
  breakdown shown; archive to PostgreSQL.

## 11. Helper commands (Phase 8)

`/team /budget /stats /market /ranking /players /balance /game`
(plus `/start`, `/startgame`, `/join`, `/leave`, `/cancelgame`).

## 12. Non-functional requirements

- No in-memory-only durable state; restart-safe by construction.
- Idempotent update processing by `update_id` (ledger).
- Respect Telegram flood limits (`retry_after`).
- Graceful SIGTERM/SIGINT shutdown; structured logs, no secrets.
- Tests: scoring, bid validation, timer recovery (+ Phase 0: offset
  persistence, idempotency, cleanup, shutdown smoke; Phase 1: setup
  preconditions, host-only, clamping, auto-raise, cancel, sweeps).
- `scripts/`: `cleanup.py` (Phase 0), `seed_characters.py`,
  `seed_scenarios.py`, `check_redis.py` (later phases).
- aiogram pinned `<3.33` (see requirements.txt comment).

## 13. Roadmap

| Phase | Scope                                        |
|-------|----------------------------------------------|
| 0     | Skeleton, GH Actions, docs, offset/offset recovery stub ✅ |
| 1     | `/startgame` + setup menu ✅                  |
| 2     | Category selection + characters.json loader  |
| 3     | Lobby + scenario selection                   |
| 4     | Open auction (reply bids, timers, recovery)  |
| 5     | Turn-based auction                           |
| 6     | Classic scoring + tie-breakers               |
| 7     | Scenario mode + scoring                      |
| 8     | Helper commands                              |
| 9     | PostgreSQL archive + global ranking          |
| 10    | Hardening (flood, signals, tests, metrics)   |
