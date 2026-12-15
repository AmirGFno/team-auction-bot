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

Workflow: `.github/workflows/bot-runner.yml`. Its **name must stay
`Bot Runner`** — the self-trigger contract matches on that exact name.

### Self-trigger chain

```text
 manual start
 workflow_dispatch ──┐
                      ▼
             ┌───────────────────────────────────────────────────┐
             │  run: "Bot Runner"                                │
             │  job cleanup (continue-on-error) ──► job bot      │
             │  step "Run bot": timeout-minutes: 340             │
             │  job cap: timeout-minutes: 350 (< 6 h GitHub)     │
             └────────────────────────┬──────────────────────────┘
                                      │ workflow_run:
                                      │   workflows: ["Bot Runner"]
                                      │   types: [completed]
                                      │   branches: [main]
                                      │   gap: ~1–3 min
                                      ▼
                             next run: "Bot Runner" ──► …
```

- Every **completed** run of `Bot Runner` on `main` — success, failure,
  or step timeout alike — starts the next run **~1–3 min later**. The
  chain is self-perpetuating: **~5 h 40 m of bot uptime** (the
  340-minute step cap), then the 1–3-minute restart gap, repeating.
- **During this gap, Telegram queues updates.** Auction timers are unix
  timestamps in Redis; expired auctions are resolved on next startup
  (that resolution lands with Phase 4 — see the warning below).
- **No `schedule` trigger, on purpose.** A cron firing mid-cycle would
  cancel a healthy running bot (`cancel-in-progress: true`) and race
  chain-triggered runs — ~1–3 min of needless downtime every 12 h on a
  healthy chain. The `workflow_run` chain is reliable enough on its own.
- `workflow_dispatch` — manual start; used for the **first** run after
  adding secrets (see README). **If the chain breaks** (e.g. the
  workflow file was edited in a way that stops the self-trigger),
  trigger once manually from the Actions UI → *Bot Runner* → **Run
  workflow** — the chain resumes automatically from that run's
  completion.
- `concurrency: { group: bot-runner, cancel-in-progress: true }` — one
  live run at a time; a **newly** triggered run (only `workflow_run`
  after a completed run, or a manual dispatch) never interrupts a
  healthy chain by surprise. The bot exits gracefully on SIGINT if a
  dispatch does cancel it, and the next run resumes from the Redis
  offset. Chain-triggered runs never overlap: each starts only after
  the previous one completed.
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
src/main.py                       # entry: polling loop, recovery, shutdown
src/config.py                     # pydantic-settings (env / .env)
src/strings.py                    # Persian strings (mirrors MESSAGES.md)
src/bot/dispatcher.py             # dispatcher + handlers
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
| `POLLING_TIMEOUT`| no      | getUpdates long-poll seconds, default 30 |

Secrets are `SecretStr` in code; logs never contain them. Local `.env`
via `.env.example`.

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
| `game:active`            | SET   | ids of unfinished games                    |
| `game:{game_id}`         | HASH  | one game record (fields grow per phase)    |
| `user:game:{user_id}`    | STRING| the game a user is in (global uniqueness)  |
| aiogram FSM keys         | —     | RedisStorage, TTL 7 200 s                  |

Game-hash fields (Phase 0 conventions; later phases extend):

- `phase` ∈ `setup | lobby | auction | finished`
- `host_id`, `players` (JSON array, join order)
- settings: `capacity`, `initial_budget`, `team_size`, `auction_rounds`,
  `game_mode` (`classic|scenario|random`), `auction_type` (`open|turn`)
- deadlines (unix seconds, absent = no timer):
  `host_inactive_ts`, `lobby_end_ts`, `auction_end_ts`

`scripts/cleanup.py` deletes `setup`/`lobby` games whose deadline has
passed (and their bindings); `auction` deadlines belong to the bot.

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
6. Install SIGINT/SIGTERM handlers → graceful stop.
7. Poll with persisted offset.

## 9. Shutdown sequence

Signal → cancel in-flight getUpdates → (offset already durable per
update) → `emit_shutdown` → close bot session → close Redis → dispose
PostgreSQL pool → exit 0.

## 10. Game rules summary (authoritative)

Full text lives in the design notes; phases implement it in order. Key
invariants:

### Setup (`/startgame`, Phase 1)
- Group with no active game, ≥ 2 members; capacity ≤ member count.
- Host-only menu; others: «فقط سازنده می‌تواند تنظیمات را تغییر دهد.»
- Settings: capacity 2–8 (≤ members, ≥ joined), initial budget
  (default 1000), team size ≥ 1, rounds ≥ players × team size (auto-
  raise + notify if host sets lower), mode (classic/scenario/random),
  auction type (open/turn). Host inactivity 5 min → auto-cancel.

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
  persistence, idempotency, cleanup, shutdown smoke).
- `scripts/`: `cleanup.py` (Phase 0), `seed_characters.py`,
  `seed_scenarios.py`, `check_redis.py` (later phases).
- aiogram pinned `<3.33` (see requirements.txt comment).

## 13. Roadmap

| Phase | Scope                                        |
|-------|----------------------------------------------|
| 0     | Skeleton, GH Actions, docs, offset/offset recovery stub ✅ |
| 1     | `/startgame` + setup menu                     |
| 2     | Category selection + characters.json loader  |
| 3     | Lobby + scenario selection                   |
| 4     | Open auction (reply bids, timers, recovery)  |
| 5     | Turn-based auction                           |
| 6     | Classic scoring + tie-breakers               |
| 7     | Scenario mode + scoring                      |
| 8     | Helper commands                              |
| 9     | PostgreSQL archive + global ranking          |
| 10    | Hardening (flood, signals, tests, metrics)   |
