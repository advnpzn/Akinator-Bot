# Akinator Bot

A resource-efficient Telegram Akinator bot for Linux hosts.
Python 3.12+, akipy 2.0.0, python-telegram-bot 22.8, and SQLite with WAL.
Private chats use Akinator's current question images; inline games use text.

## Docker deployment

Install Docker Engine and the Docker Compose plugin on your host.
The Dockerfile supports both ARM64 and AMD64 Linux containers. Use persistent
storage, preferably an SSD, for the database and Docker data.

```bash
cp .env.example .env
chmod 600 .env
# Edit .env locally: set BOT_TOKEN from @BotFather and your ADMIN_IDS.
./deploy/provision.sh
```

The provisioner creates an empty `.env` template if missing and stops so you can
configure it. It does not install Docker, request credentials, overwrite `.env`,
or provision cloud infrastructure. No domain, open inbound port, Redis, or
external database is required. Only **one bot process** may use a token/database.

Defaults are ceilings, not allocations: 1 CPU, 512 MB RAM, 100 resident games,
4 concurrent Akinator requests, and 16 concurrent updates. Idle CPU should be
low because processing is asynchronous. Actual memory usage and throughput must be
measured on your deployment host; resource limits do not promise a particular capacity.
When admission is full, users receive a busy response; live games are not evicted.

```bash
docker compose ps
docker compose logs --tail=50 bot
docker stats --no-stream
```

The local health probe checks maintenance
and database readiness, not Telegram/Akinator availability. Docker marks an
unhealthy container but does not automatically restart it for that reason.
The restart policy handles process exits.

## Optional challenge solver

akipy 2.0.0 defaults to `transport="auto"`: it tries Akinator's mobile JSON API
first and falls back to the public website if mobile startup fails. No browser
solver is required for normal operation. A reachable TRAWL/FlareSolverr endpoint
can still be configured for the website fallback path, or:

```bash
./deploy/provision.sh --solver
```

This overlay adds FlareSolverr v3.4.6, which publishes an ARM64 image, and sets
the bot's solver URL to `http://solver:8191`. It allows the solver 1 CPU and
1536 MB RAM separately from the bot. Browser solving is substantially heavier
than normal game requests; tune `SOLVER_CPUS`/`SOLVER_MEMORY` after measuring.
To stop the optional service without deleting data:

```bash
docker compose -f docker-compose.yml -f deploy/compose.solver.yaml stop solver
./deploy/provision.sh
```

Inside a container, `127.0.0.1` means that container. It cannot reach a solver
running directly on the Docker host. Supply a reachable address instead. Existing
`AKIPY_SOLVER_URL` takes precedence over `SOLVER_URL`; remove stale settings.

## Development

```bash
uv sync --frozen --python 3.12
uv run --frozen pytest
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen akinator-bot
```

The tests block real socket connections. They exercise the released akipy 2.0.0
code, SQLite migrations/transactions, actual Telegram handler dispatch with a
simulated Bot API, game failure paths, callback revisions, ordering, and resource
cleanup. CI builds both AMD64 and ARM64 images.

## Configuration

See [.env.example](.env.example) for every operational setting.

- `BOT_TOKEN`: required, injected through the environment or ignored `.env`.
  `BOT_TOKEN_FILE` supports a mounted secret file when `BOT_TOKEN` is absent.
- `ADMIN_IDS`: your own Telegram user IDs. Administration works in private chats.
  Shared `ADMIN_SECRET` unlocks have been removed.
- `DATABASE_PATH`: defaults to `data/akinator.db`; Compose uses `/app/data/akinator.db`.
- `MAX_CONCURRENT_AKI_CALLS`: start at 4; increase only if upstream latency,
  memory, and error rates remain acceptable.
- `MAX_CONCURRENT_GAMES`: bounds resident session/client state independently
  of registered users. Session expiry defaults to 20 minutes.
- `ACTION_TIMEOUT_SECONDS`: bounds a complete upstream operation. An ambiguous
  timeout ends the game instead of replaying a possibly accepted action.
- `REGISTER_COMMANDS`: set true to register/update the Telegram command menu on
  startup (`setMyCommands`). Leaving it on keeps new commands in sync. The menu
  only lists user commands; admin-only commands remain private.
- `BUTTON_COLORS`: set true for coloured buttons, such as a green Yes, a red No and a blue Play.
  Off by default. Telegram apps from before February 2026 show the normal buttons.
- `EMOJI`: set true for premium emoji in messages and buttons. Off by default.
  Telegram requires the bot owner to have Telegram Premium. Where a message can't
  show premium emoji, users see the normal ones. If Telegram refuses them three times
  in a row, the bot stays with the normal ones until the next restart. Inline games
  always keep the normal ones.
- `EVENT_RETENTION_DAYS`: trims ended-game records and events, retaining user totals.

Turn on inline mode in BotFather with `/setinline`. Inline feedback is not needed:
invitations allocate a session only when their owner presses Start.

## Updates and existing installations

Before the first upgrade, make a backup. The database migration adds a game ledger
and indexes while preserving existing users and scores. The Compose volume keeps
the previous name, `akinator-data`; do not run `docker compose down --volumes`.
Old active games are not restored across a restart. They expire safely, with
completed results preserved. Live session restoration requires a supported akipy
snapshot API and validation of upstream cookie/network affinity.

Remove old hard-coded solver settings and configure your own admin IDs. The bot
no longer joins external Docker networks or uses host networking. Its callbacks
include a revision; old buttons from the previous version expire.

```bash
./deploy/provision.sh   # Build and replace the bot while retaining its data volume
```

Keep the previous image/tag and backup for rollback. Roll back the application
only after checking database compatibility; never restore a backup over a running
SQLite writer.

## Backups

Use SQLite's online backup API, rather than copying only a live `.db` file:

```bash
docker compose exec bot python -m akinator_bot.backup /app/data/backups/backup-$(date -u +%Y%m%dT%H%M%SZ).db
```

The command checks integrity, sets private permissions, and refuses to overwrite
an existing backup. Copy backups to another device using `docker compose cp` and
schedule them with your host's timer/cron. Backups inside the same Docker volume
do not protect against disk failure. Restore with the bot stopped, preserving the
current database and sidecar files before replacing them, and check ownership
(UID/GID 1000) and `PRAGMA integrity_check` before restarting.

## Build proxies

For a build environment with a custom trusted TLS root, pass its CA bundle as an
optional BuildKit secret. The bundle is used only during dependency installation;
it is not copied into the image. TLS and lockfile hash verification remain enabled.

```bash
docker build --secret id=build_ca,src=/path/to/trusted-ca-bundle.pem -t akinator-bot:3.6.0 .
```

## Leaderboards, streaks, history, and sharing

- `/leaderboard` has **Today**, **Week** (current calendar week, UTC), and
  **All time** views. Daily/weekly tabs count only games started/finished in that
  period. Group chats also get a **This chat / Global** scope toggle.
- `/play` during a live game offers **Continue**, which moves the game to a new
  message, or **Cancel**. Every menu screen has a **Back** button.
- `/history` lists recent games with the guessed name or result, question count,
  and timestamp. Games played before names were stored show only the result.
- Daily play streaks are tracked per user (same UTC day keeps the streak,
  yesterday extends it, a gap resets it) and shown in `/me` and leaderboards.
- Finished games include **Share result**, which opens an inline card with who
  Akinator guessed in your last game, your stats, a **Challenge me** deep link,
  and a play button. Challenge links show a banner comparing the target's last
  game; accepting plays a tagged challenge and DMs both players the result
  afterward.
- `/language` (alias `/lang`) is the single language setting: it applies to
  both Akinator questions and the bot interface. There is no separate UI
  language field or command. The bot loads static key/value catalogs from
  `src/akinator_bot/locales/*.json` for every Akinator language code (English,
  Arabic, Chinese, German, Spanish, French, Hebrew, Italian, Japanese, Korean,
  Dutch, Polish, Portuguese, Russian, Turkish, Indonesian, plus the Hindi
  catalog). No translation API is called at runtime.

## Admin, reports, and broadcasts

- `/admin` opens a redesigned panel with a rich **Overview** (service uptime,
  solver, last upstream success/error, users, activity today/week, top streak,
  open reports, schedules, last broadcast, and backup status), users, events,
  sessions, reports, broadcasts, schedules, and history.
- Users can send `/report <message>` or use the **Report problem** button on a
  failed game. Reports are rate-limited and listed under `/admin` → **Reports**.
  Admins can resolve a report or **Reply** directly to the reporter; replies are
  DM'd and the report is closed.
- Users can be looked up by numeric ID in `/admin` → **Users** → **Find user**.
  Admins can ban/unban a user there; banned users cannot start private or inline
  games. Admin accounts cannot be banned.
- **Broadcast** (`/admin` → Broadcast or `/broadcast [message]`) supports line
  breaks and Telegram HTML tags (`<b>`, `<i>`, `<code>`, links). Previews include
  target selection (**All**, **Active 7d**, or a specific question language) and
  optional **Schedule** (`30m`, `2h`, `1d`, or `YYYY-MM-DD HH:MM` UTC). Scheduled
  announcements are listed in `/admin` → **Scheduled** and can be cancelled.
  Delivery runs in the background, handles blocked users and flood waits, and
  records sent/blocked/failed totals in **History**.
- `/admin` → **Maintenance notice** (or `/maintenance [message]`) broadcasts an
  offline notice and automatically announces when the bot starts again. A bot
  that is killed or loses connectivity cannot announce its own outage; use an
  external monitor for unplanned downtime warnings.
- When `LEADERBOARD_BROADCAST_ENABLED=true`, the bot broadcasts daily and weekly
  top leaderboards once per day at `LEADERBOARD_BROADCAST_HOUR` UTC.
- When `BACKUP_ENABLED=true`, the bot takes online SQLite backups every
  `BACKUP_INTERVAL_HOURS` into `BACKUP_DIR` (default `data/backups`) and prunes
  backups older than `BACKUP_RETENTION_DAYS`.
- **API telemetry:** upstream Akinator operations (`start`, `answer`, `back`,
  `choose`, `exclude`) are recorded with success/failure, error type, latency,
  and UTC day. `/admin` → **API stats** shows today/week/month/all-time totals,
  pass/fail counts, success rate, average latency, per-operation breakdown, top
  errors, and the last 7 days. Only aggregate operations are stored.
- **Per-user analytics & Wrapped:** daily aggregates per user (games, outcomes,
  questions, active days, API calls/failures) are stored in `user_daily_stats`,
  preserved independently of event/game retention. `/admin` → **Wrapped** (or
  `/wrapped <year>`) previews and sends a personalized `Year in Review` message
  to every user with activity that year. Game metadata (language/theme) is kept
  for 400 days by default (`GAME_RETENTION_DAYS`). No private messages or report
  contents are included in analytics.

## Commands

`/play`, `/cancel`, `/me`, `/history`, `/leaderboard`, `/language` (`/lang`),
`/theme`, `/childmode`, `/report`, `/help`, `/stats`, and `/admin` (private-chat
admins). Admin-only commands include `/broadcast`, `/maintenance`, and `/wrapped`.

See [architecture and recovery](docs/architecture.md) for invariants and scaling boundaries.
