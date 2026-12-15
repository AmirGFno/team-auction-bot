# team-auction-bot — ربات مزایدهٔ تیمی

A Persian-language Telegram **group** game bot: players bid on
characters with an in-game budget, build teams, and the best-scored team
wins. Runs entirely on **GitHub Actions** (long polling — no VPS, no
webhook); all durable state lives in **Redis** (Upstash) and
**PostgreSQL** (Supabase/Neon).

📖 Docs: [docs/SPEC.md](docs/SPEC.md) (architecture & rules) ·
[docs/GAMEPLAY.md](docs/GAMEPLAY.md) (scoring) ·
[docs/MESSAGES.md](docs/MESSAGES.md) (Persian strings).

## Setup (production)

1. **Create the bot** — talk to [@BotFather](https://t.me/BotFather),
   run `/newbot`, copy the token (`BOT_TOKEN`).
2. **Create Upstash Redis** — <https://upstash.com> (free tier), copy the
   `rediss://…` connection URL (`REDIS_URL`).
3. **Create PostgreSQL** — [Supabase](https://supabase.com) or
   [Neon](https://neon.tech) (free tier), copy the asyncpg connection
   URL: `postgresql+asyncpg://user:password@host:5432/dbname`
   (`DATABASE_URL`).
4. **Add GitHub Secrets** — in the repo: *Settings → Secrets and
   variables → Actions*, add `BOT_TOKEN`, `REDIS_URL`, `DATABASE_URL`
   (optional: `ADMIN_IDS` comma-separated, `LOG_LEVEL`), and
   **`CHAIN_TOKEN`**: a fine-grained PAT — *Settings → Developer
   settings → Fine-grained tokens → Generate new token* — scoped to
   **only this repository** with permission **Actions: Read and
   write** (the chain uses it instead of `GITHUB_TOKEN`, which GitHub
   otherwise uses to silence the next hop; PATs expire after at most
   1 year — renew it and the chain recovers with one manual run).
5. **Run** — push to `main`, open the **Actions** tab, enable the
   *Bot Runner* and *Bot Chain* workflows, then trigger *Bot Runner*
   **once manually** via **Run workflow** (`workflow_dispatch`). From
   then on every run is **automatic**: *Bot Chain* dispatches the next
   run about 1–3 min after each completed run (~5 h 40 m of bot uptime
   per cycle), using the `CHAIN_TOKEN` PAT. Two files, because GitHub
   forbids a workflow from listening to itself.

The workflow runs a **cleanup job first** (purges expired lobby/setup
entries), then the bot (`python -m src.main`). The update offset is
persisted in Redis after every update, so consecutive runs never
re-process old messages.

## Local development

```bash
cp .env.example .env        # fill in BOT_TOKEN; point the URLs at compose:
#   REDIS_URL=redis://redis:6379/0
#   DATABASE_URL=postgresql+asyncpg://auction:auction@postgres:5432/auction

docker compose up --build   # bot + redis + postgres
```

Without Docker (needs a local Redis/Postgres or fake services):

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m src.main
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Covers: config parsing, Redis offset persistence & idempotency ledger
(two consecutive runs = no duplicate handling), auction-deadline recovery
scan, cleanup of expired entries, dispatcher wiring, a full
boot → poll → SIGTERM shutdown smoke test, an end-to-end run against a
fake Telegram API, and the Phase 1 setup flow (preconditions, host-only
enforcement, clamping, auto-raised rounds, cancel, inactivity sweep).

## Troubleshooting

- **Chain stopped?** Manually trigger from the Actions UI: *Bot Runner*
  → **Run workflow**. The chain resumes automatically from that run's
  completion. The hop lives in a separate *Bot Chain* workflow (GitHub
  rejects a workflow that listens to itself); if *Bot Chain* shows a
  failed run, read its log — a `CHAIN_TOKEN secret is not set` error
  means the PAT secret is missing/expired (renew it), and it only
  skips a hop when a *Bot Runner* run is already queued or in
  progress.
- During each ~1–3 min restart gap Telegram keeps queuing updates; they
  are processed when the next run starts (offset persisted in Redis).

## Layout

```
.github/workflows/bot-runner.yml  # bot jobs: cleanup → bot, manual dispatch
.github/workflows/bot-chain.yml   # chain: listens to completed Bot Runner runs
src/main.py                       # polling loop, recovery, sweeps, graceful shutdown
src/config.py                     # env / .env settings (pydantic-settings)
src/bot/dispatcher.py             # aiogram dispatcher wiring
src/bot/handlers/startgame.py     # /startgame + setup callbacks (Phase 1)
src/bot/keyboards/setup.py        # setup-menu inline keyboards
src/game/models.py                # Game schema + Redis serialization
src/game/store.py                 # game / group-index CRUD
src/db/redis.py                   # offset, idempotency, deadline scans
src/db/postgres.py                # async SQLAlchemy engine (archive: Phase 9)
scripts/cleanup.py                # expired lobby/setup entry removal
tests/                            # pytest + pytest-asyncio + fakeredis
```

## Status

Phases 0–1 complete:

- **Phase 0** — skeleton, GitHub Actions self-trigger chain, docs, tests.
- **Phase 1** — `/startgame` setup menu: host-only settings with
  submenus (capacity/budget/team size/rounds/mode/auction type), preset
  buttons, auto-raised rounds, cancel, and the 5-minute inactivity sweep
  (Redis timestamps, recovered at startup + every 60 s).

Next: Phase 2 (character categories) — see the roadmap in
[docs/SPEC.md](docs/SPEC.md#13-roadmap).
