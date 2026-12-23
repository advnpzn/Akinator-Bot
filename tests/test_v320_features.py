import asyncio
import os
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

from akinator_bot.automation import maybe_run_backup, process_due_schedules
from akinator_bot.backup import prune_backups
from akinator_bot.db import _period_bounds
from akinator_bot.handlers.admin import _parse_schedule_time
from akinator_bot.handlers.leaderboard import build_daily_digest
from akinator_bot.i18n import t


async def test_period_and_chat_leaderboards_filter_games(database):
    for uid, name in ((1, "Alice"), (2, "Bob")):
        await database.upsert_user(uid, first_name=name)
    await database.start_game("old1", 1, chat_id=-999)
    await database.record_action("old1", 0, 5, "playing")
    await database.finish_game("old1", "correct")
    await database.conn.execute(
        "UPDATE games SET started_at='2020-01-01T00:00:00+00:00', "
        "finished_at='2020-01-01T00:05:00+00:00' WHERE session_id='old1'"
    )
    await database.conn.execute("UPDATE user_daily_stats SET day='2020-01-01'")
    await database.conn.commit()
    await database.start_game("today1", 1, chat_id=-100)
    await database.record_action("today1", 0, 2, "playing")
    await database.finish_game("today1", "correct")
    await database.start_game("today2", 2, chat_id=-200)
    await database.record_action("today2", 0, 1, "playing")
    await database.finish_game("today2", "correct")

    daily = await database.leaderboard("correct_guess", period="day", limit=10)
    by_user = {e.user_id: e for e in daily}
    assert by_user[1].value == 1
    assert by_user[1].total == 1
    assert by_user[2].value == 1
    weekly = await database.leaderboard("correct_guess", period="week", limit=10)
    assert {e.user_id: e.value for e in weekly} == {1: 1, 2: 1}
    all_time = await database.leaderboard("correct_guess", period="all", limit=10)
    by_user = {e.user_id: e for e in all_time}
    assert by_user[1].value == 2
    assert by_user[2].value == 1

    chat_daily = await database.leaderboard("correct_guess", period="day", chat_id=-100, limit=10)
    assert len(chat_daily) == 1
    assert chat_daily[0].user_id == 1
    assert chat_daily[0].value == 1
    questions = await database.leaderboard("total_questions", period="day", chat_id=-100, limit=10)
    assert questions[0].value == 2
    chat_all = await database.leaderboard("correct_guess", period="all", chat_id=-100, limit=10)
    assert chat_all[0].user_id == 1
    assert chat_all[0].value == 1

    history = await database.list_user_games(1)
    assert [row["session_id"] for row in history] == ["today1", "old1"]
    assert history[0]["status"] == "correct"
    assert history[0]["questions"] == 2


async def test_streaks_increment_same_day_and_reset_after_gap(database):
    await database.upsert_user(1, first_name="Alice")
    await database.conn.execute(
        "UPDATE users SET last_played_day = date('now', '-1 day'), current_streak = 3, "
        "longest_streak = 3 WHERE user_id = 1"
    )
    await database.conn.commit()
    assert await database.start_game("streak1", 1)
    user = await database.get_user(1)
    assert (user.current_streak, user.longest_streak) == (4, 4)
    assert await database.start_game("streak2", 1)
    user = await database.get_user(1)
    assert user.current_streak == 4
    await database.conn.execute(
        "UPDATE users SET last_played_day = date('now', '-5 day') WHERE user_id = 1"
    )
    await database.conn.commit()
    assert await database.start_game("streak3", 1)
    user = await database.get_user(1)
    assert (user.current_streak, user.longest_streak) == (1, 4)


async def test_report_reply_targets_schedules_and_moderation(database):
    await database.upsert_user(1, first_name="Alice")
    await database.upsert_user(2, first_name="Bob")
    await database.upsert_user(3, first_name="Cara")
    await database.set_language(2, "es")
    user2 = await database.get_user(2)
    assert (user2.aki_lang, user2.ui_lang) == ("es", "es")
    await database.conn.execute(
        "UPDATE users SET last_seen_at='2020-01-01T00:00:00+00:00' WHERE user_id=3"
    )
    await database.conn.commit()
    assert await database.list_user_ids("all") == [1, 2, 3]
    assert await database.list_user_ids("lang:es") == [2]
    assert await database.list_user_ids("active:7") == [1, 2]
    assert await database.list_user_ids("lang:en") == [1, 3]
    for target, count in {"all": 3, "lang:es": 1, "active:7": 2}.items():
        assert await database.count_audience(target) == count

    report_id = await database.add_report(1, "something broke")
    row = await database.reply_report(report_id, "We are fixing it.")
    assert row is not None and row["id"] == report_id
    assert await database.count_open_reports() == 0
    stored = await database.list_reports(status="resolved")
    assert stored[0]["admin_reply"] == "We are fixing it."
    assert stored[0]["replied_at"] is not None

    assert await database.set_banned(2, True)
    assert (await database.get_user(2)).is_banned
    assert await database.set_banned(2, False)
    assert not (await database.get_user(2)).is_banned

    when = "2030-01-01T00:00:00+00:00"
    sid = await database.add_scheduled_broadcast(1, "broadcast", "later", "HTML", "lang:es", when)
    assert await database.count_pending_scheduled() == 1
    rows = await database.list_scheduled_broadcasts()
    assert rows[0]["id"] == sid and rows[0]["target"] == "lang:es"
    assert await database.cancel_scheduled_broadcast(sid)
    assert await database.count_pending_scheduled() == 0
    sid2 = await database.add_scheduled_broadcast(
        1, "broadcast", "now", None, "all", "2020-01-01T00:00:00+00:00"
    )
    due = await database.due_scheduled_broadcasts("2030-01-01T00:00:00+00:00")
    assert [r["id"] for r in due] == [sid2]
    assert await database.due_scheduled_broadcasts("2030-01-01T00:00:00+00:00") == []


async def test_schedule_parser_and_daily_digest(database):
    assert _parse_schedule_time("30m") is not None
    assert _parse_schedule_time("2h") is not None
    assert _parse_schedule_time("2030-01-01 10:30") is not None
    assert _parse_schedule_time("bad") is None

    await database.upsert_user(1, first_name="Alice")
    await database.start_game("digest", 1)
    await database.record_action("digest", 0, 1, "playing")
    await database.finish_game("digest", "correct")
    digest = await build_daily_digest(database)
    assert digest is not None
    assert "Alice" in digest
    assert "Today" in digest and "This week" in digest
    assert t("hi", "BTN_PLAY") != "Play"
    day_start, day_end = _period_bounds("day")
    stats = await database.period_stats(day_start, day_end)
    assert stats["starts"] == 1 and stats["wins"] == 1


async def test_automation_processes_due_schedule_and_backup(database, settings, tmp_path):
    await database.upsert_user(1, first_name="Alice")
    await database.add_scheduled_broadcast(
        9, "broadcast", "scheduled hello", None, "all", "2020-01-01T00:00:00+00:00"
    )
    bot = SimpleNamespace(send_message=AsyncMock())
    app = SimpleNamespace(bot=bot, bot_data={"db": database})
    await process_due_schedules(app)
    tasks = list(app.bot_data.get("background_tasks", set()))
    if tasks:
        await asyncio.gather(*tasks)
    bot.send_message.assert_awaited()
    row = await database.latest_broadcast()
    assert row["message"] == "scheduled hello"
    assert row["status"] == "completed"
    scheduled = await database.list_scheduled_broadcasts(status="queued")
    assert len(scheduled) == 1

    backup_dir = tmp_path / "backups"
    old = backup_dir / "backup-old.db"
    backup_dir.mkdir()
    old.write_bytes(b"old")
    old.chmod(0o600)
    os_time = 1_000_000
    os.utime(old, (os_time, os_time))
    cfg = replace(
        settings,
        backup_enabled=True,
        backup_dir=backup_dir,
        backup_interval_hours=24,
        backup_retention_days=7,
    )
    await maybe_run_backup(app, cfg)
    assert await database.get_state("backup_last_status") == "ok"
    files = list(backup_dir.glob("backup-*.db"))
    assert len(files) == 1 and files[0].name != "backup-old.db"
    assert not old.exists()
    await maybe_run_backup(app, cfg)
    assert len(list(backup_dir.glob("backup-*.db"))) == 1
    assert prune_backups(backup_dir, 7) == 0
