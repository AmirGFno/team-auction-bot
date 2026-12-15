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
   (optional: `ADMIN_IDS` comma-separated, `LOG_LEVEL`).
5. **Run** — push to `main`, open the **Actions** tab, enable the
   *Bot Runner* workflow, then trigger it **once manually** via
   **Run workflow** (`workflow_dispatch`). From then on every run is
   **automatic**: each completed run re-triggers the next one about
   1–3 min later (~5 h 40 m of bot uptime per cycle).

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
scan, cleanup of expired entries, dispatcher wiring, and a full
boot → poll → SIGTERM shutdown smoke test.

## Troubleshooting

- **Chain stopped?** Manually trigger from the Actions UI: *Bot Runner*
  → **Run workflow**. The chain resumes automatically from that run's
  completion.
- During each ~1–3 min restart gap Telegram keeps queuing updates; they
  are processed when the next run starts (offset persisted in Redis).

## Layout

```
.github/workflows/bot-runner.yml  # self-trigger chain, manual dispatch (cleanup → bot)
src/main.py                       # polling loop, recovery, graceful shutdown
src/config.py                     # env / .env settings (pydantic-settings)
src/bot/dispatcher.py             # aiogram dispatcher & handlers
src/db/redis.py                   # offset, idempotency, deadline scans
src/db/postgres.py                # async SQLAlchemy engine (archive: Phase 9)
scripts/cleanup.py                # expired lobby/setup entry removal
tests/                            # pytest + pytest-asyncio + fakeredis
```

## Status

Phase 0 complete (skeleton + GitHub Actions + docs + tests). Later
phases: setup menu → categories → lobby → auctions → scoring → archive →
hardening — see the roadmap in [docs/SPEC.md](docs/SPEC.md#13-roadmap).
