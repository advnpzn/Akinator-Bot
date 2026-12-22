"""Async SQLite persistence for users, stats, and leaderboards."""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import wraps
from pathlib import Path
from typing import Any, Literal

import aiosqlite

logger = logging.getLogger(__name__)

LeadColumn = Literal[
    "total_guess",
    "correct_guess",
    "wrong_guess",
    "total_questions",
    "win_rate",
    "current_streak",
]
LeadPeriod = Literal["all", "day", "week"]

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;
PRAGMA busy_timeout=5000;

CREATE TABLE IF NOT EXISTS users (
    user_id          INTEGER PRIMARY KEY,
    first_name       TEXT,
    last_name        TEXT,
    username         TEXT,
    language_code    TEXT,
    aki_lang         TEXT NOT NULL DEFAULT 'en',
    aki_theme        TEXT NOT NULL DEFAULT 'c',
    child_mode       INTEGER NOT NULL DEFAULT 1,
    total_guess      INTEGER NOT NULL DEFAULT 0,
    correct_guess    INTEGER NOT NULL DEFAULT 0,
    wrong_guess      INTEGER NOT NULL DEFAULT 0,
    unfinished_guess INTEGER NOT NULL DEFAULT 0,
    total_questions  INTEGER NOT NULL DEFAULT 0,
    current_streak   INTEGER NOT NULL DEFAULT 0,
    longest_streak   INTEGER NOT NULL DEFAULT 0,
    last_played_day  TEXT,
    ui_lang          TEXT NOT NULL DEFAULT 'en',
    is_banned        INTEGER NOT NULL DEFAULT 0,
    first_seen_at    TEXT NOT NULL,
    last_seen_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_users_correct ON users(correct_guess DESC);
CREATE INDEX IF NOT EXISTS idx_users_total ON users(total_guess DESC);
CREATE INDEX IF NOT EXISTS idx_users_wrong ON users(wrong_guess DESC);
CREATE INDEX IF NOT EXISTS idx_users_questions ON users(total_questions DESC);

CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    event_type TEXT NOT NULL,
    user_id    INTEGER,
    detail     TEXT
);

CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts DESC);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type, ts DESC);
CREATE INDEX IF NOT EXISTS idx_users_recent ON users(last_seen_at DESC, user_id);
CREATE INDEX IF NOT EXISTS idx_users_first_seen ON users(first_seen_at);
CREATE TABLE IF NOT EXISTS games (
    session_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    status TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0,
    questions INTEGER NOT NULL DEFAULT 0,
    chat_id INTEGER,
    challenge_from INTEGER,
    aki_lang TEXT,
    aki_theme TEXT,
    child_mode INTEGER,
    guess TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_games_status ON games(status);
CREATE INDEX IF NOT EXISTS idx_games_finished ON games(finished_at);
CREATE INDEX IF NOT EXISTS idx_games_started ON games(started_at);
CREATE TABLE IF NOT EXISTS inline_invitations (
    inline_message_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    user_id     INTEGER,
    category    TEXT,
    message     TEXT NOT NULL,
    context     TEXT,
    status      TEXT NOT NULL DEFAULT 'open',
    admin_reply TEXT,
    replied_at  TEXT,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_reports_status_ts ON reports(status, ts DESC);
CREATE TABLE IF NOT EXISTS broadcasts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    admin_id    INTEGER NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'broadcast',
    message     TEXT NOT NULL,
    target      TEXT NOT NULL DEFAULT 'all',
    status      TEXT NOT NULL DEFAULT 'running',
    total       INTEGER NOT NULL DEFAULT 0,
    sent        INTEGER NOT NULL DEFAULT 0,
    blocked     INTEGER NOT NULL DEFAULT 0,
    failed      INTEGER NOT NULL DEFAULT 0,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_broadcasts_ts ON broadcasts(ts DESC);
CREATE TABLE IF NOT EXISTS service_state (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_daily (
    day         TEXT NOT NULL,
    kind        TEXT NOT NULL,
    ok          INTEGER NOT NULL,
    error_type  TEXT NOT NULL DEFAULT '',
    calls       INTEGER NOT NULL DEFAULT 0,
    latency_ms  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, kind, ok, error_type)
);
CREATE INDEX IF NOT EXISTS idx_api_daily_day ON api_daily(day);
CREATE TABLE IF NOT EXISTS user_daily_stats (
    day         TEXT NOT NULL,
    user_id     INTEGER NOT NULL,
    started     INTEGER NOT NULL DEFAULT 0,
    correct     INTEGER NOT NULL DEFAULT 0,
    wrong       INTEGER NOT NULL DEFAULT 0,
    cancelled   INTEGER NOT NULL DEFAULT 0,
    expired     INTEGER NOT NULL DEFAULT 0,
    failed      INTEGER NOT NULL DEFAULT 0,
    blocked     INTEGER NOT NULL DEFAULT 0,
    soundlike   INTEGER NOT NULL DEFAULT 0,
    questions   INTEGER NOT NULL DEFAULT 0,
    api_calls   INTEGER NOT NULL DEFAULT 0,
    api_failed  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, user_id)
);
CREATE INDEX IF NOT EXISTS idx_user_daily_user_day ON user_daily_stats(user_id, day);
CREATE TABLE IF NOT EXISTS scheduled_broadcasts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT NOT NULL,
    run_at      TEXT NOT NULL,
    admin_id    INTEGER NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'broadcast',
    message     TEXT NOT NULL,
    parse_mode  TEXT,
    target      TEXT NOT NULL DEFAULT 'all',
    status      TEXT NOT NULL DEFAULT 'pending',
    queued_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_scheduled_status_run
    ON scheduled_broadcasts(status, run_at);
"""


def _utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _period_bounds(period: str, now: datetime | None = None) -> tuple[str | None, str | None]:
    if period == "all":
        return None, None
    current = now or datetime.now(UTC)
    if period == "day":
        start = current.replace(hour=0, minute=0, second=0, microsecond=0)
        return start.replace(microsecond=0).isoformat(), (start + timedelta(days=1)).isoformat()
    if period == "week":
        start = (current - timedelta(days=current.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return start.isoformat(), (start + timedelta(days=7)).isoformat()
    return None, None


def _streak_cutoff() -> str:
    """Oldest last-played day (UTC) that still keeps a streak alive."""
    return (datetime.now(UTC).date() - timedelta(days=1)).isoformat()


@dataclass(slots=True)
class UserRow:
    user_id: int
    first_name: str | None
    last_name: str | None
    username: str | None
    language_code: str | None
    aki_lang: str
    aki_theme: str
    child_mode: bool
    total_guess: int
    correct_guess: int
    wrong_guess: int
    unfinished_guess: int
    total_questions: int
    current_streak: int
    longest_streak: int
    last_played_day: str | None
    ui_lang: str
    is_banned: bool
    first_seen_at: str
    last_seen_at: str

    @property
    def display_name(self) -> str:
        if self.username:
            return f"@{self.username}"
        name = " ".join(p for p in (self.first_name, self.last_name) if p)
        return name or str(self.user_id)

    @property
    def win_rate(self) -> float:
        finished = self.correct_guess + self.wrong_guess
        if finished <= 0:
            return 0.0
        return 100.0 * self.correct_guess / finished

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> UserRow:
        keys = row.keys()
        last_played_day = row["last_played_day"] if "last_played_day" in keys else None
        # The stored streak is only rewritten by the next game, so a gap ends it here.
        streak_alive = bool(last_played_day and last_played_day >= _streak_cutoff())
        return cls(
            user_id=row["user_id"],
            first_name=row["first_name"],
            last_name=row["last_name"],
            username=row["username"],
            language_code=row["language_code"],
            aki_lang=row["aki_lang"] or "en",
            aki_theme=(row["aki_theme"] if "aki_theme" in keys else None) or "c",
            child_mode=bool(row["child_mode"]),
            total_guess=row["total_guess"] or 0,
            correct_guess=row["correct_guess"] or 0,
            wrong_guess=row["wrong_guess"] or 0,
            unfinished_guess=row["unfinished_guess"] or 0,
            total_questions=row["total_questions"] or 0,
            current_streak=(row["current_streak"] or 0) if streak_alive else 0,
            longest_streak=(row["longest_streak"] if "longest_streak" in keys else 0) or 0,
            last_played_day=last_played_day,
            ui_lang=(row["ui_lang"] if "ui_lang" in keys else None) or "en",
            is_banned=bool(row["is_banned"]) if "is_banned" in keys else False,
            first_seen_at=row["first_seen_at"],
            last_seen_at=row["last_seen_at"],
        )


@dataclass(slots=True)
class LeaderboardEntry:
    rank: int
    user_id: int
    display_name: str
    value: float
    correct: int
    total: int
    win_rate: float


def serialized(method):
    @wraps(method)
    async def wrapped(self, *args, **kwargs):
        async with self.guard():
            return await method(self, *args, **kwargs)

    return wrapped


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._db: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()
        self._owner: asyncio.Task | None = None

    @asynccontextmanager
    async def guard(self):
        task = asyncio.current_task()
        if self._owner is task:
            yield
            return
        async with self._lock:
            self._owner = task
            try:
                yield
            except BaseException:
                # An open transaction left here would break the next write.
                if self._db is not None and self._db.in_transaction:
                    await self._db.rollback()
                raise
            finally:
                self._owner = None

    @asynccontextmanager
    async def transaction(self):
        async with self.guard():
            try:
                await self.conn.execute("BEGIN IMMEDIATE")
                yield
                await self.conn.commit()
            except BaseException:
                await self.conn.rollback()
                raise

    @serialized
    async def connect(self) -> None:
        if self._db is not None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._db = await aiosqlite.connect(self.path)
            self._db.row_factory = aiosqlite.Row
            await self._db.executescript(SCHEMA)
            await self._migrate()
            await self._db.execute(
                "UPDATE games SET status='expired', finished_at=? WHERE finished_at IS NULL",
                (_utc_now(),),
            )
            await self._db.execute(
                "UPDATE broadcasts SET status='interrupted', finished_at=? "
                "WHERE finished_at IS NULL",
                (_utc_now(),),
            )
            await self._db.commit()
        except BaseException:
            await self.close()
            raise
        logger.info("SQLite ready at %s", self.path)

    async def _ensure_column(self, table: str, column: str, definition: str) -> None:
        assert self._db is not None
        async with self._db.execute(f"PRAGMA table_info({table})") as cur:
            cols = {row[1] for row in await cur.fetchall()}
        if column not in cols:
            await self._db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            logger.info("migrated %s.%s", table, column)

    async def _migrate(self) -> None:
        """Add columns introduced after the first schema."""
        assert self._db is not None
        await self._ensure_column("users", "aki_theme", "TEXT NOT NULL DEFAULT 'c'")
        await self._ensure_column("users", "current_streak", "INTEGER NOT NULL DEFAULT 0")
        await self._ensure_column("users", "longest_streak", "INTEGER NOT NULL DEFAULT 0")
        await self._ensure_column("users", "last_played_day", "TEXT")
        await self._ensure_column("users", "ui_lang", "TEXT NOT NULL DEFAULT 'en'")
        await self._ensure_column("users", "is_banned", "INTEGER NOT NULL DEFAULT 0")
        await self._ensure_column("games", "chat_id", "INTEGER")
        await self._ensure_column("games", "challenge_from", "INTEGER")
        await self._ensure_column("games", "aki_lang", "TEXT")
        await self._ensure_column("games", "aki_theme", "TEXT")
        await self._ensure_column("games", "child_mode", "INTEGER")
        await self._ensure_column("games", "guess", "TEXT")
        await self._ensure_column("reports", "admin_reply", "TEXT")
        await self._ensure_column("reports", "replied_at", "TEXT")
        await self._ensure_column("broadcasts", "target", "TEXT NOT NULL DEFAULT 'all'")
        await self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_games_user_started ON games(user_id, started_at DESC)"
        )
        await self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_games_chat_started ON games(chat_id, started_at DESC)"
        )
        await self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_users_streak ON users(current_streak DESC)"
        )
        await self._backfill_user_daily()
        await self._sync_ui_lang_to_aki()

    async def _sync_ui_lang_to_aki(self) -> None:
        assert self._db is not None
        async with self._db.execute(
            "SELECT value FROM service_state WHERE key='sync_ui_lang_aki_v1'"
        ) as cur:
            if await cur.fetchone() is not None:
                return
        await self._db.execute("UPDATE users SET ui_lang = aki_lang WHERE ui_lang != aki_lang")
        await self._db.execute(
            "INSERT INTO service_state(key,value,updated_at) VALUES('sync_ui_lang_aki_v1','1',?)",
            (_utc_now(),),
        )
        await self._db.commit()
        logger.info("synced users.ui_lang to aki_lang")

    async def _backfill_user_daily(self) -> None:
        assert self._db is not None
        async with self._db.execute(
            "SELECT value FROM service_state WHERE key='backfill_user_daily_v1'"
        ) as cur:
            if await cur.fetchone() is not None:
                return
        await self._db.execute(
            """
            INSERT INTO user_daily_stats(
                day, user_id, started, correct, wrong, cancelled, expired,
                failed, blocked, soundlike, questions
            )
            SELECT day, user_id, SUM(started), SUM(correct), SUM(wrong),
                   SUM(cancelled), SUM(expired), SUM(failed), SUM(blocked),
                   SUM(soundlike), SUM(questions)
            FROM (
                SELECT substr(started_at, 1, 10) AS day, user_id,
                       1 AS started, 0 AS correct, 0 AS wrong, 0 AS cancelled,
                       0 AS expired, 0 AS failed, 0 AS blocked, 0 AS soundlike,
                       questions AS questions
                FROM games WHERE started_at IS NOT NULL
                UNION ALL
                SELECT substr(finished_at, 1, 10) AS day, user_id,
                       0 AS started,
                       CASE WHEN status='correct' THEN 1 ELSE 0 END,
                       CASE WHEN status='wrong' THEN 1 ELSE 0 END,
                       CASE WHEN status='cancelled' THEN 1 ELSE 0 END,
                       CASE WHEN status='expired' THEN 1 ELSE 0 END,
                       CASE WHEN status='failed' THEN 1 ELSE 0 END,
                       CASE WHEN status='blocked' THEN 1 ELSE 0 END,
                       CASE WHEN status='soundlike' THEN 1 ELSE 0 END,
                       0 AS questions
                FROM games WHERE finished_at IS NOT NULL
            )
            GROUP BY day, user_id
            ON CONFLICT(day, user_id) DO UPDATE SET
                started=excluded.started, correct=excluded.correct,
                wrong=excluded.wrong, cancelled=excluded.cancelled,
                expired=excluded.expired, failed=excluded.failed,
                blocked=excluded.blocked, soundlike=excluded.soundlike,
                questions=excluded.questions
            """
        )
        await self._db.execute(
            "INSERT INTO service_state(key,value,updated_at) "
            "VALUES('backfill_user_daily_v1','1',?)",
            (_utc_now(),),
        )
        await self._db.commit()
        logger.info("backfilled user_daily_stats from games")

    @serialized
    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("Database is not connected")
        return self._db

    @serialized
    async def upsert_user(
        self,
        user_id: int,
        *,
        first_name: str | None = None,
        last_name: str | None = None,
        username: str | None = None,
        language_code: str | None = None,
        default_aki_lang: str = "en",
        default_child_mode: bool = True,
        default_theme: str = "c",
    ) -> UserRow:
        now = _utc_now()
        await self.conn.execute(
            """
            INSERT INTO users (
                user_id, first_name, last_name, username, language_code,
                aki_lang, ui_lang, aki_theme, child_mode, first_seen_at, last_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                first_name = excluded.first_name,
                last_name = excluded.last_name,
                username = excluded.username,
                language_code = excluded.language_code,
                last_seen_at = excluded.last_seen_at
            """,
            (
                user_id,
                first_name,
                last_name,
                username,
                language_code,
                default_aki_lang,
                default_aki_lang,
                default_theme,
                1 if default_child_mode else 0,
                now,
                now,
            ),
        )
        await self.conn.commit()
        user = await self.get_user(user_id)
        assert user is not None
        return user

    @serialized
    async def get_user(self, user_id: int) -> UserRow | None:
        if not 0 < user_id < 2**63:  # IDs typed into a link can exceed SQLite's integer.
            return None
        async with self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        return UserRow.from_row(row) if row else None

    @serialized
    async def ensure_user(
        self,
        user_id: int,
        *,
        first_name: str | None = None,
        last_name: str | None = None,
        username: str | None = None,
        language_code: str | None = None,
        default_aki_lang: str = "en",
        default_child_mode: bool = True,
        default_theme: str = "c",
    ) -> UserRow:
        existing = await self.get_user(user_id)
        if existing is None:
            return await self.upsert_user(
                user_id,
                first_name=first_name,
                last_name=last_name,
                username=username,
                language_code=language_code,
                default_aki_lang=default_aki_lang,
                default_child_mode=default_child_mode,
                default_theme=default_theme,
            )
        if (existing.first_name, existing.last_name, existing.username, existing.language_code) == (
            first_name,
            last_name,
            username,
            language_code or existing.language_code,
        ) and existing.last_seen_at[:10] == _utc_now()[:10]:
            return existing
        # Refresh changed profiles or once per day, rather than on every command.
        await self.conn.execute(
            """
            UPDATE users SET
                first_name = ?, last_name = ?, username = ?,
                language_code = COALESCE(?, language_code),
                last_seen_at = ?
            WHERE user_id = ?
            """,
            (first_name, last_name, username, language_code, _utc_now(), user_id),
        )
        await self.conn.commit()
        user = await self.get_user(user_id)
        assert user is not None
        return user

    @serialized
    async def set_language(self, user_id: int, lang: str) -> None:
        await self.conn.execute(
            "UPDATE users SET aki_lang = ?, ui_lang = ?, last_seen_at = ? WHERE user_id = ?",
            (lang, lang, _utc_now(), user_id),
        )
        await self.conn.commit()

    @serialized
    async def set_theme(self, user_id: int, theme: str) -> None:
        await self.conn.execute(
            "UPDATE users SET aki_theme = ?, last_seen_at = ? WHERE user_id = ?",
            (theme, _utc_now(), user_id),
        )
        await self.conn.commit()

    @serialized
    async def set_child_mode(self, user_id: int, enabled: bool) -> None:
        await self.conn.execute(
            "UPDATE users SET child_mode = ?, last_seen_at = ? WHERE user_id = ?",
            (1 if enabled else 0, _utc_now(), user_id),
        )
        await self.conn.commit()

    @serialized
    async def set_banned(self, user_id: int, banned: bool) -> bool:
        cursor = await self.conn.execute(
            "UPDATE users SET is_banned = ? WHERE user_id = ?",
            (1 if banned else 0, user_id),
        )
        await self.conn.commit()
        return bool(cursor.rowcount)

    @serialized
    async def total_users(self) -> int:
        async with self.conn.execute("SELECT COUNT(*) AS c FROM users") as cur:
            row = await cur.fetchone()
        return int(row["c"]) if row else 0

    @serialized
    async def total_games(self) -> int:
        async with self.conn.execute("SELECT COALESCE(SUM(total_guess), 0) AS c FROM users") as cur:
            row = await cur.fetchone()
        return int(row["c"]) if row else 0

    @serialized
    async def log_event(
        self,
        event_type: str,
        user_id: int | None = None,
        detail: str | None = None,
    ) -> None:
        await self.conn.execute(
            "INSERT INTO events (ts, event_type, user_id, detail) VALUES (?, ?, ?, ?)",
            (_utc_now(), event_type, user_id, detail),
        )
        await self.conn.commit()

    @serialized
    async def recent_events(self, limit: int = 20) -> list[dict[str, Any]]:
        async with self.conn.execute(
            """
            SELECT e.ts, e.event_type, e.user_id, e.detail, u.username, u.first_name
            FROM events e
            LEFT JOIN users u ON u.user_id = e.user_id
            ORDER BY e.id DESC
            LIMIT ?
            """,
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    @serialized
    async def list_users(self, offset: int = 0, limit: int = 10) -> list[UserRow]:
        async with self.conn.execute(
            """
            SELECT * FROM users
            ORDER BY last_seen_at DESC, user_id
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ) as cur:
            rows = await cur.fetchall()
        return [UserRow.from_row(r) for r in rows]

    @staticmethod
    def _audience(target: str) -> tuple[str, tuple[Any, ...]]:
        if target == "all":
            return "", ()
        if target == "told":
            return (
                "WHERE user_id IN (SELECT value FROM json_each("
                "(SELECT value FROM service_state WHERE key='maintenance_told')))",
                (),
            )
        kind, _, value = target.partition(":")
        if kind == "active":
            try:
                days = max(1, min(365, int(value)))
            except ValueError:
                days = 7
            cutoff = (datetime.now(UTC) - timedelta(days=days)).replace(microsecond=0).isoformat()
            return "WHERE last_seen_at >= ?", (cutoff,)
        if kind == "lang":
            return "WHERE aki_lang = ?", (value,)
        raise ValueError(f"Unknown broadcast audience: {target}")

    @serialized
    async def list_user_ids(self, target: str = "all") -> list[int]:
        where, params = self._audience(target)
        async with self.conn.execute(
            f"SELECT user_id FROM users {where} ORDER BY user_id", params
        ) as cur:
            rows = await cur.fetchall()
        return [int(r["user_id"]) for r in rows]

    @serialized
    async def count_audience(self, target: str = "all") -> int:
        where, params = self._audience(target)
        async with self.conn.execute(f"SELECT COUNT(*) FROM users {where}", params) as cur:
            return int((await cur.fetchone())[0])

    @serialized
    async def add_report(
        self,
        user_id: int,
        message: str,
        *,
        category: str | None = None,
        context: str | None = None,
    ) -> int:
        async with self.transaction():
            cursor = await self.conn.execute(
                "INSERT INTO reports(ts,user_id,category,message,context) VALUES(?,?,?,?,?)",
                (_utc_now(), user_id, category, message, context),
            )
            report_id = int(cursor.lastrowid or 0)
            await self.conn.execute(
                "INSERT INTO events(ts,event_type,user_id,detail) VALUES(?,'user_report',?,?)",
                (_utc_now(), user_id, f"report #{report_id}"),
            )
            return report_id

    @serialized
    async def count_open_reports(self) -> int:
        async with self.conn.execute(
            "SELECT COUNT(*) AS c FROM reports WHERE status='open'"
        ) as cur:
            row = await cur.fetchone()
        return int(row["c"]) if row else 0

    @serialized
    async def list_reports(
        self, *, limit: int = 5, offset: int = 0, status: str = "open"
    ) -> list[dict[str, Any]]:
        async with self.conn.execute(
            """
            SELECT r.*, u.username, u.first_name
            FROM reports r
            LEFT JOIN users u ON u.user_id = r.user_id
            WHERE r.status = ?
            ORDER BY r.id DESC
            LIMIT ? OFFSET ?
            """,
            (status, limit, offset),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    @serialized
    async def resolve_report(self, report_id: int) -> bool:
        cursor = await self.conn.execute(
            "UPDATE reports SET status='resolved', resolved_at=? WHERE id=? AND status='open'",
            (_utc_now(), report_id),
        )
        await self.conn.commit()
        return bool(cursor.rowcount)

    @serialized
    async def reply_report(self, report_id: int, reply: str) -> dict[str, Any] | None:
        async with self.transaction():
            async with self.conn.execute(
                "SELECT * FROM reports WHERE id=? AND status='open'", (report_id,)
            ) as cur:
                row = await cur.fetchone()
            if row is None:
                return None
            now = _utc_now()
            await self.conn.execute(
                "UPDATE reports SET status='resolved', admin_reply=?, replied_at=?, "
                "resolved_at=? WHERE id=?",
                (reply, now, now, report_id),
            )
            return dict(row)

    @serialized
    async def create_broadcast(
        self,
        admin_id: int,
        kind: str,
        message: str,
        total: int,
        *,
        target: str = "all",
    ) -> int:
        async with self.transaction():
            cursor = await self.conn.execute(
                "INSERT INTO broadcasts(ts,admin_id,kind,message,target,status,total) "
                "VALUES(?,?,?,?,?,'running',?)",
                (_utc_now(), admin_id, kind, message, target, total),
            )
            broadcast_id = int(cursor.lastrowid or 0)
            await self.conn.execute(
                "INSERT INTO events(ts,event_type,user_id,detail) VALUES(?,'broadcast',?,?)",
                (_utc_now(), admin_id, f"{kind} #{broadcast_id} total={total} target={target}"),
            )
            return broadcast_id

    @serialized
    async def list_broadcasts(self, *, limit: int = 8, offset: int = 0) -> list[dict[str, Any]]:
        async with self.conn.execute(
            "SELECT * FROM broadcasts ORDER BY id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    @serialized
    async def latest_broadcast(self) -> dict[str, Any] | None:
        async with self.conn.execute("SELECT * FROM broadcasts ORDER BY id DESC LIMIT 1") as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    @serialized
    async def add_scheduled_broadcast(
        self,
        admin_id: int,
        kind: str,
        message: str,
        parse_mode: str | None,
        target: str,
        run_at: str,
    ) -> int:
        cursor = await self.conn.execute(
            "INSERT INTO scheduled_broadcasts"
            "(created_at,run_at,admin_id,kind,message,parse_mode,target,status) "
            "VALUES(?,?,?,?,?,?,?,'pending')",
            (_utc_now(), run_at, admin_id, kind, message, parse_mode, target),
        )
        await self.conn.commit()
        return int(cursor.lastrowid or 0)

    @serialized
    async def list_scheduled_broadcasts(
        self, *, limit: int = 8, offset: int = 0, status: str = "pending"
    ) -> list[dict]:
        async with self.conn.execute(
            "SELECT * FROM scheduled_broadcasts WHERE status = ? "
            "ORDER BY run_at, id LIMIT ? OFFSET ?",
            (status, limit, offset),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    @serialized
    async def count_pending_scheduled(self) -> int:
        async with self.conn.execute(
            "SELECT COUNT(*) AS c FROM scheduled_broadcasts WHERE status='pending'"
        ) as cur:
            row = await cur.fetchone()
        return int(row["c"]) if row else 0

    @serialized
    async def cancel_scheduled_broadcast(self, schedule_id: int) -> bool:
        cursor = await self.conn.execute(
            "UPDATE scheduled_broadcasts SET status='cancelled' WHERE id=? AND status='pending'",
            (schedule_id,),
        )
        await self.conn.commit()
        return bool(cursor.rowcount)

    @serialized
    async def due_scheduled_broadcasts(self, now_iso: str) -> list[dict[str, Any]]:
        async with self.transaction():
            async with self.conn.execute(
                "SELECT * FROM scheduled_broadcasts "
                "WHERE status='pending' AND run_at <= ? ORDER BY run_at, id",
                (now_iso,),
            ) as cur:
                rows = await cur.fetchall()
            result = [dict(r) for r in rows]
            if result:
                placeholders = ",".join("?" for _ in result)
                await self.conn.execute(
                    f"UPDATE scheduled_broadcasts SET status='queued', queued_at=? "
                    f"WHERE id IN ({placeholders})",
                    (_utc_now(), *[r["id"] for r in result]),
                )
            return result

    @serialized
    async def finish_broadcast(
        self,
        broadcast_id: int,
        status: str,
        *,
        total: int,
        sent: int,
        blocked: int,
        failed: int,
    ) -> None:
        await self.conn.execute(
            "UPDATE broadcasts SET status=?, total=?, sent=?, blocked=?, failed=?, "
            "finished_at=? WHERE id=?",
            (status, total, sent, blocked, failed, _utc_now(), broadcast_id),
        )
        await self.conn.commit()

    @serialized
    async def get_state(self, key: str) -> str | None:
        async with self.conn.execute("SELECT value FROM service_state WHERE key=?", (key,)) as cur:
            row = await cur.fetchone()
        return str(row["value"]) if row else None

    @serialized
    async def set_state(self, key: str, value: str) -> None:
        await self.conn.execute(
            "INSERT INTO service_state(key,value,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, "
            "updated_at=excluded.updated_at",
            (key, value, _utc_now()),
        )
        await self.conn.commit()

    @serialized
    async def announce_maintenance(self, target: str) -> None:
        """Remember who is told, so the same people hear that the bot is back.

        The IDs are kept, because an audience such as "active" changes over time.
        """
        told = set(await self.list_user_ids(target))
        if await self.get_state("maintenance_announced") == "1":
            told.update(await self.list_user_ids("told"))
        await self.set_state("maintenance_told", json.dumps(sorted(told)))
        await self.set_state("maintenance_announced", "1")

    _USER_DAILY_COLUMNS = frozenset(
        {
            "started",
            "correct",
            "wrong",
            "cancelled",
            "expired",
            "failed",
            "blocked",
            "soundlike",
            "questions",
            "api_calls",
            "api_failed",
        }
    )

    async def _bump_user_daily(self, day: str, user_id: int, **deltas: int) -> None:
        cols = {
            key: int(value)
            for key, value in deltas.items()
            if value and key in self._USER_DAILY_COLUMNS
        }
        if not cols:
            return
        keys = list(cols)
        values = [cols[key] for key in keys]
        placeholders = ",".join("?" for _ in keys)
        updates = ",".join(f"{key}=MAX(0,{key}+excluded.{key})" for key in keys)
        await self.conn.execute(
            f"INSERT INTO user_daily_stats(day,user_id,{','.join(keys)}) "
            f"VALUES(?,?,{placeholders}) ON CONFLICT(day,user_id) DO UPDATE SET {updates}",
            (day, user_id, *values),
        )

    @serialized
    async def record_api_call(
        self,
        day: str,
        kind: str,
        ok: bool,
        latency_ms: int,
        error_type: str = "",
        user_id: int | None = None,
    ) -> None:
        async with self.transaction():
            await self.conn.execute(
                "INSERT INTO api_daily(day,kind,ok,error_type,calls,latency_ms) "
                "VALUES(?,?,?,?,1,?) "
                "ON CONFLICT(day,kind,ok,error_type) DO UPDATE SET "
                "calls=calls+1, latency_ms=latency_ms+excluded.latency_ms",
                (day, kind, 1 if ok else 0, error_type or "", max(0, int(latency_ms))),
            )
            if user_id is not None:
                await self._bump_user_daily(
                    day,
                    user_id,
                    api_calls=1,
                    api_failed=0 if ok else 1,
                )

    @staticmethod
    def _api_where(start_day: str | None, end_day: str | None) -> tuple[str, tuple[Any, ...]]:
        clauses: list[str] = []
        params: list[Any] = []
        if start_day is not None:
            clauses.append("day >= ?")
            params.append(start_day)
        if end_day is not None:
            clauses.append("day < ?")
            params.append(end_day)
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", tuple(params)

    @serialized
    async def api_summary(
        self, start_day: str | None = None, end_day: str | None = None
    ) -> dict[str, Any]:
        where, params = self._api_where(start_day, end_day)
        async with self.conn.execute(
            "SELECT COALESCE(SUM(calls), 0) AS total, "
            "COALESCE(SUM(CASE WHEN ok=1 THEN calls ELSE 0 END), 0) AS ok, "
            "COALESCE(SUM(CASE WHEN ok=0 THEN calls ELSE 0 END), 0) AS failed, "
            "COALESCE(SUM(latency_ms), 0) AS latency_ms "
            f"FROM api_daily{where}",
            params,
        ) as cur:
            row = await cur.fetchone()
        total = int(row["total"] or 0)
        ok = int(row["ok"] or 0)
        failed = int(row["failed"] or 0)
        latency = int(row["latency_ms"] or 0)
        return {
            "total": total,
            "ok": ok,
            "failed": failed,
            "latency_ms": latency,
            "success_rate": (100.0 * ok / total) if total else 0.0,
            "avg_latency_ms": (latency / total) if total else 0.0,
        }

    @serialized
    async def api_breakdown(
        self, start_day: str | None = None, end_day: str | None = None
    ) -> list[dict[str, Any]]:
        where, params = self._api_where(start_day, end_day)
        async with self.conn.execute(
            "SELECT kind, COALESCE(SUM(calls), 0) AS total, "
            "COALESCE(SUM(CASE WHEN ok=1 THEN calls ELSE 0 END), 0) AS ok, "
            "COALESCE(SUM(CASE WHEN ok=0 THEN calls ELSE 0 END), 0) AS failed, "
            "COALESCE(SUM(latency_ms), 0) AS latency_ms "
            f"FROM api_daily{where} GROUP BY kind ORDER BY total DESC, kind",
            params,
        ) as cur:
            rows = await cur.fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            total = int(row["total"] or 0)
            ok = int(row["ok"] or 0)
            result.append(
                {
                    "kind": row["kind"],
                    "total": total,
                    "ok": ok,
                    "failed": int(row["failed"] or 0),
                    "latency_ms": int(row["latency_ms"] or 0),
                    "success_rate": (100.0 * ok / total) if total else 0.0,
                    "avg_latency_ms": (int(row["latency_ms"] or 0) / total) if total else 0.0,
                }
            )
        return result

    @serialized
    async def api_errors(
        self,
        start_day: str | None = None,
        end_day: str | None = None,
        *,
        limit: int = 6,
    ) -> list[dict[str, Any]]:
        where, params = self._api_where(start_day, end_day)
        prefix = " WHERE ok=0 AND error_type != ''"
        clause = prefix + (" AND " + where.removeprefix(" WHERE ") if where else "")
        async with self.conn.execute(
            "SELECT error_type, COALESCE(SUM(calls), 0) AS calls "
            f"FROM api_daily{clause} GROUP BY error_type ORDER BY calls DESC LIMIT ?",
            (*params, limit),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(row) for row in rows]

    @serialized
    async def api_daily_series(self, limit: int = 7) -> list[dict[str, Any]]:
        async with self.conn.execute(
            "SELECT day, COALESCE(SUM(calls), 0) AS total, "
            "COALESCE(SUM(CASE WHEN ok=1 THEN calls ELSE 0 END), 0) AS ok, "
            "COALESCE(SUM(CASE WHEN ok=0 THEN calls ELSE 0 END), 0) AS failed, "
            "COALESCE(SUM(latency_ms), 0) AS latency_ms "
            "FROM api_daily GROUP BY day ORDER BY day DESC LIMIT ?",
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
        result = []
        for row in rows:
            total = int(row["total"] or 0)
            result.append(
                {
                    "day": row["day"],
                    "total": total,
                    "ok": int(row["ok"] or 0),
                    "failed": int(row["failed"] or 0),
                    "avg_latency_ms": (int(row["latency_ms"] or 0) / total if total else 0.0),
                }
            )
        return result

    @serialized
    async def leaderboard(
        self,
        category: LeadColumn,
        *,
        period: LeadPeriod = "all",
        chat_id: int | None = None,
        limit: int = 10,
        offset: int = 0,
        min_games: int = 1,
    ) -> list[LeaderboardEntry]:
        col_map = {
            "total_guess": "total_guess",
            "correct_guess": "correct_guess",
            "wrong_guess": "wrong_guess",
            "total_questions": "total_questions",
            "current_streak": "current_streak",
        }
        if category == "current_streak":
            sql = """
            SELECT user_id, first_name, last_name, username,
                   correct_guess, wrong_guess, total_guess, total_questions,
                   current_streak AS score
            FROM users
            WHERE current_streak > 0 AND last_played_day >= ? AND is_banned = 0
              AND (? IS NULL OR user_id IN (SELECT user_id FROM games WHERE chat_id = ?))
            ORDER BY current_streak DESC, correct_guess DESC, total_guess DESC, user_id
            LIMIT ? OFFSET ?
            """
            params: tuple[Any, ...] = (_streak_cutoff(), chat_id, chat_id, limit, offset)
        elif period == "all" and chat_id is None:
            if category == "win_rate":
                sql = """
                SELECT user_id, first_name, last_name, username,
                       correct_guess, wrong_guess, total_guess, total_questions,
                       CASE
                         WHEN (correct_guess + wrong_guess) > 0
                         THEN (100.0 * correct_guess / (correct_guess + wrong_guess))
                         ELSE 0
                       END AS score
                FROM users
                WHERE (correct_guess + wrong_guess) >= ? AND is_banned = 0
                ORDER BY score DESC, correct_guess DESC, total_guess DESC, user_id
                LIMIT ? OFFSET ?
                """
                params = (min_games, limit, offset)
            else:
                col = col_map[category]
                sql = f"""
                SELECT user_id, first_name, last_name, username,
                       correct_guess, wrong_guess, total_guess, total_questions,
                       {col} AS score
                FROM users
                WHERE {col} > 0 AND is_banned = 0
                ORDER BY {col} DESC, correct_guess DESC, user_id
                LIMIT ? OFFSET ?
                """
                params = (limit, offset)
        else:
            start, end = _period_bounds(period)
            base_params: list[Any]
            if chat_id is None:
                # Daily totals are already kept per user; reading every game
                # here would hold the only connection for all players.
                scores = """
                SELECT user_id, SUM(started) AS total_guess, SUM(correct) AS correct_guess,
                       SUM(wrong) AS wrong_guess, SUM(questions) AS total_questions
                FROM user_daily_stats WHERE day >= ? AND day < ?
                GROUP BY user_id
                """
                base_params = [start[:10], end[:10]]
            else:
                scores = """
                SELECT g.user_id,
                    SUM(CASE WHEN ? IS NULL OR (g.started_at >= ? AND g.started_at < ?)
                        THEN 1 ELSE 0 END) AS total_guess,
                    SUM(CASE WHEN g.status='correct'
                        AND (? IS NULL OR (g.finished_at >= ? AND g.finished_at < ?))
                        THEN 1 ELSE 0 END) AS correct_guess,
                    SUM(CASE WHEN g.status='wrong'
                        AND (? IS NULL OR (g.finished_at >= ? AND g.finished_at < ?))
                        THEN 1 ELSE 0 END) AS wrong_guess,
                    SUM(CASE WHEN ? IS NULL OR (g.started_at >= ? AND g.started_at < ?)
                        THEN g.questions ELSE 0 END) AS total_questions
                FROM games g WHERE g.chat_id = ?
                GROUP BY g.user_id
                """
                base_params = [start, start, end] * 4 + [chat_id]
            agg_sql = f"""
            SELECT s.user_id, u.first_name, u.last_name, u.username,
                   s.correct_guess, s.wrong_guess, s.total_guess, s.total_questions
            FROM ({scores}) s JOIN users u ON u.user_id = s.user_id AND u.is_banned = 0
            """
            if category == "win_rate":
                sql = (
                    agg_sql
                    + " WHERE (s.correct_guess + s.wrong_guess) >= ? "
                    + " ORDER BY (100.0 * s.correct_guess / "
                    + "NULLIF(s.correct_guess + s.wrong_guess, 0)) DESC, "
                    + "s.correct_guess DESC, s.total_guess DESC, s.user_id "
                    + "LIMIT ? OFFSET ?"
                )
                params = tuple(base_params + [min_games, limit, offset])
            else:
                col = col_map[category]
                sql = (
                    agg_sql
                    + f" WHERE s.{col} > 0 ORDER BY s.{col} DESC, "
                    + "s.correct_guess DESC, s.user_id LIMIT ? OFFSET ?"
                )
                params = tuple(base_params + [limit, offset])

        async with self.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()

        entries: list[LeaderboardEntry] = []
        for i, row in enumerate(rows):
            uname = row["username"]
            if uname:
                display = f"@{uname}"
            else:
                name = " ".join(p for p in (row["first_name"], row["last_name"]) if p)
                display = name or str(row["user_id"])
            correct = row["correct_guess"] or 0
            wrong = row["wrong_guess"] or 0
            finished = correct + wrong
            wr = (100.0 * correct / finished) if finished else 0.0
            if category == "win_rate":
                value = wr
            elif category == "current_streak":
                value = float(row["score"] or 0)
            else:
                value = float(row[category] or 0)
            entries.append(
                LeaderboardEntry(
                    rank=offset + i + 1,
                    user_id=row["user_id"],
                    display_name=display,
                    value=value,
                    correct=correct,
                    total=row["total_guess"] or 0,
                    win_rate=wr,
                )
            )
        return entries

    @serialized
    async def start_game(
        self,
        sid: str,
        user_id: int,
        *,
        chat_id: int | None = None,
        challenge_from: int | None = None,
        aki_lang: str | None = None,
        aki_theme: str | None = None,
        child_mode: bool | None = None,
    ) -> bool:
        today = datetime.now(UTC).date()
        today_s = today.isoformat()
        yesterday_s = (today - timedelta(days=1)).isoformat()
        async with self.transaction():
            cursor = await self.conn.execute(
                "INSERT INTO games"
                "(session_id,user_id,status,started_at,chat_id,challenge_from,"
                "aki_lang,aki_theme,child_mode) "
                "VALUES(?,?,'playing',?,?,?,?,?,?) ON CONFLICT(session_id) DO NOTHING",
                (
                    sid,
                    user_id,
                    _utc_now(),
                    chat_id,
                    challenge_from,
                    aki_lang,
                    aki_theme,
                    None if child_mode is None else (1 if child_mode else 0),
                ),
            )
            if not cursor.rowcount:
                return False
            async with self.conn.execute(
                "SELECT current_streak, longest_streak, last_played_day FROM users WHERE user_id=?",
                (user_id,),
            ) as cur:
                row = await cur.fetchone()
            current = int(row["current_streak"] or 0) if row else 0
            longest = int(row["longest_streak"] or 0) if row else 0
            last_day = row["last_played_day"] if row else None
            if last_day == today_s:
                new_streak = max(1, current)
            elif last_day == yesterday_s:
                new_streak = current + 1
            else:
                new_streak = 1
            new_longest = max(longest, new_streak)
            await self.conn.execute(
                "UPDATE users SET total_guess=total_guess+1, "
                "unfinished_guess=unfinished_guess+1, current_streak=?, "
                "longest_streak=?, last_played_day=? WHERE user_id=?",
                (new_streak, new_longest, today_s, user_id),
            )
            await self.conn.execute(
                "INSERT INTO events(ts,event_type,user_id,detail) VALUES(?,'game_start',?,?)",
                (_utc_now(), user_id, sid),
            )
            await self._bump_user_daily(today_s, user_id, started=1)
            return True

    @serialized
    async def record_action(
        self,
        sid: str,
        revision: int,
        delta: int,
        status: str,
        outcome: str | None = None,
        *,
        guess: str | None = None,
    ) -> bool:
        async with self.transaction():
            cursor = await self.conn.execute(
                "UPDATE games SET revision=revision+1, questions=MAX(0,questions+?), status=?, "
                "guess=? WHERE session_id=? AND revision=? AND finished_at IS NULL",
                (delta, status, guess, sid, revision),
            )
            if not cursor.rowcount:
                return False
            await self.conn.execute(
                "UPDATE users SET total_questions=MAX(0,total_questions+?) "
                "WHERE user_id=(SELECT user_id FROM games WHERE session_id=?)",
                (delta, sid),
            )
            if delta:
                async with self.conn.execute(
                    "SELECT user_id FROM games WHERE session_id=?", (sid,)
                ) as cur:
                    row = await cur.fetchone()
                if row is not None:
                    await self._bump_user_daily(
                        datetime.now(UTC).date().isoformat(),
                        int(row["user_id"]),
                        questions=delta,
                    )
            if outcome is not None:
                await self._finish_game(sid, outcome)
            return True

    @serialized
    async def finish_game(self, sid: str, outcome: str) -> bool:
        async with self.transaction():
            return await self._finish_game(sid, outcome)

    async def _finish_game(self, sid: str, outcome: str) -> bool:
        if outcome not in {
            "correct",
            "wrong",
            "cancelled",
            "expired",
            "failed",
            "blocked",
            "soundlike",
        }:
            raise ValueError("Invalid game outcome")
        finished_at = _utc_now()
        cursor = await self.conn.execute(
            "UPDATE games SET status=?, finished_at=? WHERE session_id=? AND finished_at IS NULL",
            (outcome, finished_at, sid),
        )
        if not cursor.rowcount:
            return False
        async with self.conn.execute("SELECT user_id FROM games WHERE session_id=?", (sid,)) as cur:
            row = await cur.fetchone()
        user_id = int(row["user_id"]) if row is not None else None
        if outcome in {"correct", "wrong"}:
            column = "correct_guess" if outcome == "correct" else "wrong_guess"
            await self.conn.execute(
                f"UPDATE users SET {column}={column}+1, "
                "unfinished_guess=MAX(0,unfinished_guess-1) "
                "WHERE user_id=(SELECT user_id FROM games WHERE session_id=?)",
                (sid,),
            )
        await self.conn.execute(
            "INSERT INTO events(ts,event_type,user_id,detail) "
            "SELECT ?,?,user_id,session_id FROM games WHERE session_id=?",
            (_utc_now(), "game_" + outcome, sid),
        )
        if user_id is not None:
            await self._bump_user_daily(
                datetime.now(UTC).date().isoformat(),
                user_id,
                **{outcome: 1},
            )
        return True

    @serialized
    async def list_user_games(self, user_id: int, limit: int = 8) -> list[dict[str, Any]]:
        async with self.conn.execute(
            "SELECT session_id, status, questions, guess, started_at, finished_at, chat_id "
            "FROM games WHERE user_id = ? ORDER BY started_at DESC LIMIT ?",
            (user_id, limit),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    @serialized
    async def get_last_finished_game(self, user_id: int) -> dict[str, Any] | None:
        async with self.conn.execute(
            "SELECT session_id, status, questions, guess, started_at, finished_at "
            "FROM games WHERE user_id = ? AND status IN ('correct', 'wrong') "
            "ORDER BY finished_at DESC LIMIT 1",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    @serialized
    async def period_stats(self, start: str, end: str) -> dict[str, int]:
        async with self.conn.execute(
            "SELECT SUM(started) AS starts, SUM(correct) AS wins, SUM(wrong) AS losses, "
            "SUM(questions) AS questions FROM user_daily_stats WHERE day >= ? AND day < ?",
            (start[:10], end[:10]),
        ) as cur:
            row = await cur.fetchone()
        return {
            "starts": int(row["starts"] or 0),
            "wins": int(row["wins"] or 0),
            "losses": int(row["losses"] or 0),
            "questions": int(row["questions"] or 0),
        }

    @serialized
    async def count_users_since(self, since: str) -> int:
        async with self.conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE first_seen_at >= ?", (since,)
        ) as cur:
            row = await cur.fetchone()
        return int(row["c"]) if row else 0

    @serialized
    async def wrapped_eligible_users(self, start_day: str, end_day: str) -> list[int]:
        async with self.conn.execute(
            """
            SELECT user_id FROM user_daily_stats
            WHERE day >= ? AND day < ?
            GROUP BY user_id
            HAVING SUM(started) + SUM(correct) + SUM(wrong) + SUM(questions) > 0
            ORDER BY user_id
            """,
            (start_day, end_day),
        ) as cur:
            rows = await cur.fetchall()
        return [int(r["user_id"]) for r in rows]

    @serialized
    async def user_period_stats(self, user_id: int, start_day: str, end_day: str) -> dict[str, Any]:
        async with self.conn.execute(
            """
            SELECT
                COALESCE(SUM(started), 0) AS started,
                COALESCE(SUM(correct), 0) AS correct,
                COALESCE(SUM(wrong), 0) AS wrong,
                COALESCE(SUM(cancelled), 0) AS cancelled,
                COALESCE(SUM(expired), 0) AS expired,
                COALESCE(SUM(failed), 0) AS failed,
                COALESCE(SUM(blocked), 0) AS blocked,
                COALESCE(SUM(soundlike), 0) AS soundlike,
                COALESCE(SUM(questions), 0) AS questions,
                COALESCE(SUM(api_calls), 0) AS api_calls,
                COALESCE(SUM(api_failed), 0) AS api_failed,
                COUNT(DISTINCT CASE
                    WHEN started + correct + wrong + questions > 0 THEN day
                END) AS active_days,
                MIN(CASE WHEN started + correct + wrong + questions > 0 THEN day END)
                    AS first_day,
                MAX(CASE WHEN started + correct + wrong + questions > 0 THEN day END)
                    AS last_day
            FROM user_daily_stats
            WHERE user_id = ? AND day >= ? AND day < ?
            """,
            (user_id, start_day, end_day),
        ) as cur:
            row = await cur.fetchone()
        return {
            key: int(row[key] or 0) for key in row.keys() if key not in {"first_day", "last_day"}
        } | {
            "first_day": row["first_day"],
            "last_day": row["last_day"],
        }

    @serialized
    async def user_active_days(self, user_id: int, start_day: str, end_day: str) -> list[str]:
        async with self.conn.execute(
            """
            SELECT day FROM user_daily_stats
            WHERE user_id = ? AND day >= ? AND day < ?
              AND started + correct + wrong + questions > 0
            ORDER BY day
            """,
            (user_id, start_day, end_day),
        ) as cur:
            rows = await cur.fetchall()
        return [str(r["day"]) for r in rows]

    @serialized
    async def user_favorite_theme(self, user_id: int, start_iso: str, end_iso: str) -> str | None:
        async with self.conn.execute(
            """
            SELECT COALESCE(NULLIF(aki_theme, ''), 'c') AS theme, COUNT(*) AS c
            FROM games WHERE user_id = ? AND started_at >= ? AND started_at < ?
            GROUP BY theme ORDER BY c DESC, theme LIMIT 1
            """,
            (user_id, start_iso, end_iso),
        ) as cur:
            row = await cur.fetchone()
        return str(row["theme"]) if row else None

    @serialized
    async def user_favorite_language(
        self, user_id: int, start_iso: str, end_iso: str
    ) -> str | None:
        async with self.conn.execute(
            """
            SELECT COALESCE(NULLIF(aki_lang, ''), 'en') AS lang, COUNT(*) AS c
            FROM games WHERE user_id = ? AND started_at >= ? AND started_at < ?
            GROUP BY lang ORDER BY c DESC, lang LIMIT 1
            """,
            (user_id, start_iso, end_iso),
        ) as cur:
            row = await cur.fetchone()
        return str(row["lang"]) if row else None

    @serialized
    async def user_fastest_win(self, user_id: int, start_iso: str, end_iso: str) -> int | None:
        async with self.conn.execute(
            """
            SELECT MIN(questions) AS fastest FROM games
            WHERE user_id = ? AND status = 'correct'
              AND finished_at >= ? AND finished_at < ?
            """,
            (user_id, start_iso, end_iso),
        ) as cur:
            row = await cur.fetchone()
        return int(row["fastest"]) if row and row["fastest"] is not None else None

    @serialized
    async def prune(self, days: int, game_days: int | None = None) -> None:
        keep_games = game_days if game_days is not None else max(days, 400)
        async with self.transaction():
            await self.conn.execute(
                "DELETE FROM events WHERE ts < strftime('%Y-%m-%dT%H:%M:%S','now',?)",
                (f"-{days} days",),
            )
            await self.conn.execute(
                "DELETE FROM games WHERE finished_at < strftime('%Y-%m-%dT%H:%M:%S','now',?)",
                (f"-{keep_games} days",),
            )

    @serialized
    async def claim_inline(self, inline_message_id: str) -> bool:
        async with self.transaction():
            cursor = await self.conn.execute(
                "INSERT INTO inline_invitations VALUES(?,?) "
                "ON CONFLICT(inline_message_id) DO NOTHING",
                (inline_message_id, _utc_now()),
            )
            return bool(cursor.rowcount)

    @serialized
    async def ping(self) -> None:
        async with self.conn.execute("SELECT 1") as cursor:
            await cursor.fetchone()
