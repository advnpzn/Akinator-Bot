"""Periodic tasks: scheduled broadcasts, daily leaderboards, and backups."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from akinator_bot.backup import backup, prune_backups
from akinator_bot.broadcast import schedule_broadcast
from akinator_bot.handlers.leaderboard import build_daily_digest

logger = logging.getLogger(__name__)


async def process_due_schedules(app) -> None:
    database = app.bot_data["db"]
    now_iso = datetime.now(UTC).replace(microsecond=0).isoformat()
    due = await database.due_scheduled_broadcasts(now_iso)
    for row in due:
        if row.get("kind") == "maintenance":
            await database.announce_maintenance(row.get("target", "all"))
        schedule_broadcast(
            app,
            app.bot,
            admin_id=int(row["admin_id"]),
            message=row["message"],
            kind=row["kind"],
            parse_mode=row.get("parse_mode"),
            target=row.get("target", "all"),
        )
        logger.info("Dispatched scheduled broadcast #%s", row["id"])


async def maybe_send_daily_leaderboard(app, settings) -> None:
    if not settings.leaderboard_broadcast_enabled:
        return
    now = datetime.now(UTC)
    if now.hour != settings.leaderboard_broadcast_hour:
        return
    database = app.bot_data["db"]
    today = now.date().isoformat()
    if await database.get_state("leaderboard_broadcast_date") == today:
        return
    await database.set_state("leaderboard_broadcast_date", today)
    message = await build_daily_digest(database)
    if not message:
        return
    schedule_broadcast(
        app,
        app.bot,
        admin_id=0,
        message=message,
        kind="daily_leaders",
        target="all",
    )
    logger.info("Dispatched daily leaderboard broadcast")


async def maybe_run_backup(app, settings) -> None:
    if not settings.backup_enabled:
        return
    database = app.bot_data["db"]
    now = datetime.now(UTC)
    last = await database.get_state("backup_last_at")
    if last:
        try:
            last_dt = datetime.fromisoformat(last)
            if now - last_dt < timedelta(hours=settings.backup_interval_hours):
                return
        except ValueError:
            pass
    backup_dir = settings.backup_dir or (settings.database_path.parent / "backups")
    filename = f"backup-{now.strftime('%Y%m%dT%H%M%SZ')}.db"
    destination = backup_dir / filename
    try:
        await asyncio.to_thread(backup, settings.database_path, destination)
        removed = await asyncio.to_thread(prune_backups, backup_dir, settings.backup_retention_days)
        await database.set_state("backup_last_at", now.replace(microsecond=0).isoformat())
        await database.set_state("backup_last_status", "ok")
        await database.set_state("backup_last_file", filename)
        if removed:
            logger.info("Pruned %s old backups", removed)
        logger.info("Automated backup saved: %s", filename)
    except Exception as exc:
        await database.set_state("backup_last_at", now.replace(microsecond=0).isoformat())
        await database.set_state("backup_last_status", "failed")
        logger.error("Automated backup failed: %s", type(exc).__name__)


async def run_scheduled_tasks(app, settings) -> None:
    try:
        await process_due_schedules(app)
    except Exception:
        logger.exception("Scheduled broadcast processing failed")
    try:
        await maybe_send_daily_leaderboard(app, settings)
    except Exception:
        logger.exception("Daily leaderboard dispatch failed")
    try:
        await maybe_run_backup(app, settings)
    except Exception:
        logger.exception("Backup task failed")
