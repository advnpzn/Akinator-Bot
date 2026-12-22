"""Async SQLite persistence for users, stats, and leaderboards."""

from __future__ import annotations

import asyncio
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
CREATE TABLE IF NOT EXISTS games (
    session_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    status TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0,
    questions INTEGER NOT NULL DEFAULT 0,
    chat_id INTEGER,
    challenge_from INTEGER,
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
            current_streak=(row["current_streak"] if "current_streak" in keys else 0) or 0,
            longest_streak=(row["longest_streak"] if "longest_streak" in keys else 0) or 0,
            last_played_day=row["last_played_day"] if "last_played_day" in keys else None,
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
            finally:
                self._owner = None

    @asynccontextmanager
    async def transaction(self):
        async with self.guard():
            await self.conn.execute("BEGIN IMMEDIATE")
            try:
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
        await self._ensure_column("reports", "admin_reply", "TEXT")
        await self._ensure_column("reports", "replied_at", "TEXT")
        await self._ensure_column("broadcasts", "target", "TEXT NOT NULL DEFAULT 'all'")
        await self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_games_user_started ON games(user_id, started_at DESC)"
        )
        await self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_games_chat_started ON games(chat_id, started_at DESC)"
        )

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
                aki_lang, aki_theme, child_mode, first_seen_at, last_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            "UPDATE users SET aki_lang = ?, last_seen_at = ? WHERE user_id = ?",
            (lang, _utc_now(), user_id),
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
    async def set_ui_lang(self, user_id: int, lang: str) -> None:
        await self.conn.execute(
            "UPDATE users SET ui_lang = ?, last_seen_at = ? WHERE user_id = ?",
            (lang, _utc_now(), user_id),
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

    @serialized
    async def list_user_ids(self, target: str = "all") -> list[int]:
        if target == "all":
            sql = "SELECT user_id FROM users ORDER BY user_id"
            params: tuple[Any, ...] = ()
        elif target.startswith("active:"):
            try:
                days = max(1, min(365, int(target.split(":", 1)[1])))
            except ValueError:
                days = 7
            cutoff = (datetime.now(UTC) - timedelta(days=days)).replace(microsecond=0).isoformat()
            sql = "SELECT user_id FROM users WHERE last_seen_at >= ? ORDER BY user_id"
            params = (cutoff,)
        elif target.startswith("lang:"):
            lang = target.split(":", 1)[1]
            sql = "SELECT user_id FROM users WHERE aki_lang = ? ORDER BY user_id"
            params = (lang,)
        else:
            sql = "SELECT user_id FROM users ORDER BY user_id"
            params = ()
        async with self.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [int(r["user_id"]) for r in rows]

    @serialized
    async def list_user_ids_for_target(self, target: str) -> list[int]:
        return await self.list_user_ids(target)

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
            WHERE current_streak > 0
            ORDER BY current_streak DESC, correct_guess DESC, total_guess DESC, user_id
            LIMIT ? OFFSET ?
            """
            params: tuple[Any, ...] = (limit, offset)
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
                WHERE (correct_guess + wrong_guess) >= ?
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
                WHERE {col} > 0
                ORDER BY {col} DESC, correct_guess DESC, user_id
                LIMIT ? OFFSET ?
                """
                params = (limit, offset)
        else:
            start, end = _period_bounds(period)
            agg_sql = """
            SELECT s.user_id, u.first_name, u.last_name, u.username,
                   s.correct_guess, s.wrong_guess, s.total_guess, s.total_questions
            FROM (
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
                FROM games g
                WHERE (? IS NULL OR g.chat_id = ?)
                GROUP BY g.user_id
            ) s JOIN users u ON u.user_id = s.user_id
            """
            base_params: list[Any] = [
                start,
                start,
                end,
                start,
                start,
                end,
                start,
                start,
                end,
                start,
                start,
                end,
                chat_id,
                chat_id,
            ]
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
    ) -> bool:
        today = datetime.now(UTC).date()
        today_s = today.isoformat()
        yesterday_s = (today - timedelta(days=1)).isoformat()
        async with self.transaction():
            cursor = await self.conn.execute(
                "INSERT INTO games"
                "(session_id,user_id,status,started_at,chat_id,challenge_from) "
                "VALUES(?,?,'playing',?,?,?) ON CONFLICT(session_id) DO NOTHING",
                (sid, user_id, _utc_now(), chat_id, challenge_from),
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
            return True

    @serialized
    async def record_action(
        self, sid: str, revision: int, delta: int, status: str, outcome: str | None = None
    ) -> bool:
        async with self.transaction():
            cursor = await self.conn.execute(
                "UPDATE games SET revision=revision+1, questions=MAX(0,questions+?), status=? "
                "WHERE session_id=? AND revision=? AND finished_at IS NULL",
                (delta, status, sid, revision),
            )
            if not cursor.rowcount:
                return False
            await self.conn.execute(
                "UPDATE users SET total_questions=MAX(0,total_questions+?) "
                "WHERE user_id=(SELECT user_id FROM games WHERE session_id=?)",
                (delta, sid),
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
        cursor = await self.conn.execute(
            "UPDATE games SET status=?, finished_at=? WHERE session_id=? AND finished_at IS NULL",
            (outcome, _utc_now(), sid),
        )
        if not cursor.rowcount:
            return False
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
        return True

    @serialized
    async def list_user_games(self, user_id: int, limit: int = 8) -> list[dict[str, Any]]:
        async with self.conn.execute(
            "SELECT session_id, status, questions, started_at, finished_at, chat_id "
            "FROM games WHERE user_id = ? ORDER BY started_at DESC LIMIT ?",
            (user_id, limit),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    @serialized
    async def get_last_finished_game(self, user_id: int) -> dict[str, Any] | None:
        async with self.conn.execute(
            "SELECT session_id, status, questions, started_at, finished_at "
            "FROM games WHERE user_id = ? AND status IN ('correct', 'wrong') "
            "ORDER BY finished_at DESC LIMIT 1",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    @serialized
    async def period_stats(self, start: str, end: str) -> dict[str, int]:
        async with self.conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN started_at >= ? AND started_at < ? THEN 1 ELSE 0 END), 0)
                    AS starts,
                COALESCE(SUM(CASE WHEN status='correct'
                    AND finished_at >= ? AND finished_at < ? THEN 1 ELSE 0 END), 0) AS wins,
                COALESCE(SUM(CASE WHEN status='wrong'
                    AND finished_at >= ? AND finished_at < ? THEN 1 ELSE 0 END), 0) AS losses,
                COALESCE(SUM(CASE WHEN started_at >= ? AND started_at < ?
                    THEN questions ELSE 0 END), 0) AS questions
            FROM games
            """,
            (start, end, start, end, start, end, start, end),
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
    async def prune(self, days: int) -> None:
        async with self.transaction():
            await self.conn.execute(
                "DELETE FROM events WHERE ts < strftime('%Y-%m-%dT%H:%M:%S','now',?)",
                (f"-{days} days",),
            )
            await self.conn.execute(
                "DELETE FROM games WHERE finished_at < strftime('%Y-%m-%dT%H:%M:%S','now',?)",
                (f"-{days} days",),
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
