"""Per-user yearly Wrapped summaries and personalized broadcast."""

from __future__ import annotations

import asyncio
import html
import logging
from datetime import date

from akinator_bot import i18n
from akinator_bot.broadcast import deliver_personalized_broadcast
from akinator_bot.strings import AKI_LANG_CODE
from akinator_bot.themes import theme_label

logger = logging.getLogger(__name__)


def year_bounds(year: int) -> tuple[str, str, str, str]:
    start_day = f"{year:04d}-01-01"
    end_day = f"{year + 1:04d}-01-01"
    start_iso = f"{start_day}T00:00:00+00:00"
    end_iso = f"{end_day}T00:00:00+00:00"
    return start_day, end_day, start_iso, end_iso


def longest_streak(days: list[str]) -> int:
    if not days:
        return 0
    best = current = 1
    previous = date.fromisoformat(days[0])
    for raw in days[1:]:
        current_day = date.fromisoformat(raw)
        if (current_day - previous).days == 1:
            current += 1
        else:
            current = 1
        best = max(best, current)
        previous = current_day
    return best


async def build_wrapped_message(database, user, year: int) -> str | None:
    start_day, end_day, start_iso, end_iso = year_bounds(year)
    stats = await database.user_period_stats(user.user_id, start_day, end_day)
    if (
        stats["started"] == 0
        and stats["correct"] == 0
        and stats["wrong"] == 0
        and stats["questions"] == 0
    ):
        return None
    days = await database.user_active_days(user.user_id, start_day, end_day)
    streak = longest_streak(days)
    theme = await database.user_favorite_theme(user.user_id, start_iso, end_iso)
    lang = await database.user_favorite_language(user.user_id, start_iso, end_iso)
    fastest = await database.user_fastest_win(user.user_id, start_iso, end_iso)
    finished = stats["correct"] + stats["wrong"]
    win_rate = (100.0 * stats["correct"] / finished) if finished else 0.0
    fastest_text = f"{fastest} questions" if fastest is not None else "—"
    name = html.escape(user.first_name or user.username or str(user.user_id))
    return i18n.t(
        user.ui_lang,
        "WRAPPED_MSG",
        name=name,
        year=year,
        next_year=year + 1,
        games=stats["started"],
        wins=stats["correct"],
        losses=stats["wrong"],
        win_rate=win_rate,
        questions=stats["questions"],
        active_days=stats["active_days"],
        streak=streak,
        theme=html.escape(theme_label(theme) if theme else "—"),
        language=html.escape(AKI_LANG_CODE.get(lang or "", lang or "—")),
        fastest=html.escape(fastest_text),
    )


async def build_wrapped_batch(database, year: int) -> list[tuple[int, str]]:
    start_day, end_day, _, _ = year_bounds(year)
    user_ids = await database.wrapped_eligible_users(start_day, end_day)
    messages: list[tuple[int, str]] = []
    for user_id in user_ids:
        user = await database.get_user(user_id)
        if user is None:
            continue
        text = await build_wrapped_message(database, user, year)
        if text:
            messages.append((user_id, text))
    return messages


def schedule_wrapped_broadcast(app, bot, *, admin_id: int, year: int):
    tasks: set[asyncio.Task] = app.bot_data.setdefault("background_tasks", set())

    async def runner():
        database = app.bot_data["db"]
        messages = await build_wrapped_batch(database, year)
        if not messages:
            if admin_id > 0:
                try:
                    await bot.send_message(
                        chat_id=admin_id,
                        text=f"No users have activity for {year} Wrapped.",
                    )
                except Exception:
                    pass
            return None
        result = await deliver_personalized_broadcast(
            bot,
            database,
            admin_id=admin_id,
            messages=messages,
            kind="wrapped",
            note=f"Year {year} Wrapped",
        )
        if admin_id > 0:
            summary = (
                f"Broadcast #{result.broadcast_id} (wrapped {year}) completed.\n"
                f"Sent: {result.sent}\nBlocked: {result.blocked}\n"
                f"Failed: {result.failed}\nTotal: {result.total}"
            )
            try:
                await bot.send_message(chat_id=admin_id, text=summary)
            except Exception as exc:
                logger.warning(
                    "Could not notify admin about wrapped broadcast: %s",
                    type(exc).__name__,
                )
        return result

    task = asyncio.create_task(runner(), name=f"wrapped-{year}")
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return task
