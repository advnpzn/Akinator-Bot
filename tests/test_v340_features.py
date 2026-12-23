from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx

from akinator_bot.broadcast import deliver_broadcast
from akinator_bot.game import GameService
from akinator_bot.i18n import t
from akinator_bot.wrapped import (
    build_wrapped_message,
    longest_streak,
    schedule_wrapped_broadcast,
    year_bounds,
)


def test_translation_accepts_lang_placeholder_without_kwarg_collision():
    rendered = t(
        "en",
        "ME_MSG",
        name="Alice",
        username="alice",
        user_id=1,
        lang="English",
        theme="Characters",
        child="on",
        ui_lang="English",
        total=1,
        correct=1,
        wrong=0,
        unfinished=0,
        questions=2,
        win_rate=100.0,
        current_streak=1,
        longest_streak=1,
    )
    assert "Alice" in rendered and "English" in rendered
    assert "Language" in t("en", "UI_LANG_SET", lang="English")


async def test_api_metrics_aggregate_by_period_kind_error(database):
    await database.record_api_call("2026-12-01", "start", True, 120)
    await database.record_api_call("2026-12-01", "start", True, 180)
    await database.record_api_call("2026-12-01", "answer", False, 500, "TimeoutError")
    await database.record_api_call("2026-12-02", "answer", True, 90)
    summary = await database.api_summary(None, None)
    assert summary["total"] == 4
    assert summary["ok"] == 3
    assert summary["failed"] == 1
    assert summary["success_rate"] == 75.0
    day = await database.api_summary("2026-12-01", "2026-12-02")
    assert (day["total"], day["ok"], day["failed"]) == (3, 2, 1)
    kinds = {row["kind"]: row for row in await database.api_breakdown(None, None)}
    assert kinds["start"]["total"] == 2
    assert kinds["answer"]["failed"] == 1
    errors = await database.api_errors(None, None)
    assert errors == [{"error_type": "TimeoutError", "calls": 1}]
    series = await database.api_daily_series(7)
    assert series[0]["day"] == "2026-12-02"
    assert {row["day"]: row["total"] for row in series} == {
        "2026-12-02": 1,
        "2026-12-01": 3,
    }


async def test_game_service_records_success_and_failure_metrics(game, upstream, monkeypatch):
    service = GameService(game.renderer.settings, game.db)
    upstream({"completion": "OK", "question": "Next?", "step": 1})
    await service.answer(game.session, "0")
    summary = await game.db.api_summary(None, None)
    assert (summary["total"], summary["ok"], summary["failed"]) == (1, 1, 0)
    assert (await game.db.api_breakdown(None, None))[0]["kind"] == "answer"

    monkeypatch.setattr(
        "akipy.async_akinator.async_request_handler",
        AsyncMock(side_effect=httpx.ReadTimeout("timeout")),
    )
    try:
        await service.answer(game.session, "0")
    except Exception:
        pass
    summary = await game.db.api_summary(None, None)
    assert (summary["total"], summary["ok"], summary["failed"]) == (2, 1, 1)
    errors = await game.db.api_errors(None, None)
    assert errors[0]["error_type"] == "ReadTimeout"


async def test_user_daily_stats_and_wrapped_message(database):
    assert longest_streak(["2026-01-01", "2026-01-02", "2026-01-04"]) == 2
    current_year = 2026
    start_day, end_day, _, _ = year_bounds(current_year)
    assert start_day == "2026-01-01" and end_day == "2027-01-01"

    await database.upsert_user(1, first_name="Alice")
    user = await database.get_user(1)
    await database.start_game(
        "w1",
        1,
        aki_lang="es",
        aki_theme="a",
        child_mode=True,
    )
    await database.record_action("w1", 0, 2, "playing")
    await database.finish_game("w1", "correct")
    stats = await database.user_period_stats(1, "2020-01-01", "2030-01-01")
    assert stats["started"] == 1 and stats["correct"] == 1
    assert stats["questions"] == 2 and stats["active_days"] == 1
    days = await database.user_active_days(1, "2020-01-01", "2030-01-01")
    assert len(days) == 1
    assert (
        await database.user_favorite_theme(
            1, "2020-01-01T00:00:00+00:00", "2030-01-01T00:00:00+00:00"
        )
        == "a"
    )
    assert (
        await database.user_favorite_language(
            1, "2020-01-01T00:00:00+00:00", "2030-01-01T00:00:00+00:00"
        )
        == "es"
    )
    assert (
        await database.user_fastest_win(1, "2020-01-01T00:00:00+00:00", "2030-01-01T00:00:00+00:00")
        == 2
    )

    wrapped = await build_wrapped_message(database, user, current_year)
    assert wrapped is not None
    assert "Alice" in wrapped
    assert str(current_year) in wrapped
    assert "1" in wrapped
    assert "Animals" in wrapped
    bot = SimpleNamespace(send_message=AsyncMock())
    app = SimpleNamespace(bot_data={"db": database})
    await schedule_wrapped_broadcast(app, bot, admin_id=0, year=current_year)
    assert [call.kwargs["chat_id"] for call in bot.send_message.await_args_list] == [1]
    assert "Alice" in bot.send_message.await_args.kwargs["text"]


async def test_personalized_broadcast_records_counts(database):
    await database.upsert_user(1, first_name="Alice")
    await database.upsert_user(2, first_name="Bob")

    class FakeBot:
        async def send_message(self, *, chat_id: int, text: str, parse_mode=None):
            if chat_id == 2:
                from telegram.error import Forbidden

                raise Forbidden("blocked")

    async def text_for(user_id):
        if user_id == 3:
            raise RuntimeError("one broken text")
        return {1: "<b>Hello Alice</b>", 2: "<b>Hello Bob</b>"}.get(user_id)

    result = await deliver_broadcast(
        FakeBot(),
        database,
        admin_id=9,
        message="Year 2026 Wrapped",
        kind="wrapped",
        target="personalized",
        user_ids=[3, 1, 2, 4],
        text_for=text_for,
    )
    assert (result.total, result.sent, result.blocked, result.failed) == (3, 1, 1, 1)
    row = await database.latest_broadcast()
    assert row["kind"] == "wrapped"
    assert row["target"] == "personalized"
    assert row["status"] == "completed"
