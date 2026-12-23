"""Leaderboards with daily, weekly, all-time, and group scopes."""

from __future__ import annotations

import html
import logging

from telegram import Message, Update
from telegram.constants import ChatType, ParseMode
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from akinator_bot.handlers.common import db, ensure_user, stop_spinner
from akinator_bot.i18n import t
from akinator_bot.keyboards import leaderboard_keyboard, leaderboard_page_keyboard

logger = logging.getLogger(__name__)

PAGE_SIZE = 10
VALID: set[str] = {
    "correct_guess",
    "total_guess",
    "wrong_guess",
    "total_questions",
    "win_rate",
    "current_streak",
}
PERIODS = {"all", "day", "week"}


def _bar(pct: float, width: int = 8) -> str:
    filled = max(0, min(width, round(pct / 100 * width)))
    return "[" + "#" * filled + "-" * (width - filled) + "]"


def _is_group_chat(message: Message | None) -> bool:
    return bool(
        message and message.chat and message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP)
    )


def format_leaderboard(
    category: str,
    entries,
    page: int,
    *,
    period: str = "all",
    lang: str = "en",
) -> str:
    scope_key = {"day": "SCOPE_DAY", "week": "SCOPE_WEEK", "all": "SCOPE_ALL"}.get(
        period, "SCOPE_ALL"
    )
    title = t(lang, f"LEAD_TITLE_{category}")
    lines = [t(lang, "LEAD_HEADER", scope=t(lang, scope_key), title=title)]
    if not entries:
        lines.append(t(lang, "LEAD_EMPTY"))
        return "".join(lines)

    for e in entries:
        medal = f"#{e.rank}" if e.rank <= 3 else f"{e.rank}."
        name = html.escape(e.display_name)
        if category == "win_rate":
            val = f"{e.value:.1f}% {_bar(e.value)} ({e.correct}W)"
        elif category == "total_questions":
            val = f"{int(e.value):,} q"
        elif category == "current_streak":
            val = f"{int(e.value)} days"
        else:
            val = f"{int(e.value):,}"
        lines.append(f"{medal} <b>{name}</b> - <code>{val}</code>\n")

    lines.append(t(lang, "LEAD_PAGE", page=page + 1))
    return "".join(lines)


async def show_leaderboard_intro(
    message: Message,
    *,
    edit: bool = False,
    lang: str = "en",
    is_group: bool = False,
) -> None:
    scope = "c" if is_group else "g"
    text = t(lang, "LEAD_INTRO")
    markup = leaderboard_keyboard(None, period="all", scope=scope, is_group=is_group, lang=lang)
    if edit:
        await message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)
    else:
        await message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def cmd_leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    user = await ensure_user(update, context)
    await show_leaderboard_intro(
        update.message,
        lang=user.ui_lang,
        is_group=_is_group_chat(update.message),
    )


async def lead_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    await stop_spinner(query)
    parts = query.data.split(":")
    if len(parts) == 3:
        period, scope, category, page_raw = "all", "g", parts[1], parts[2]
    elif len(parts) == 5:
        period, scope, category, page_raw = parts[1], parts[2], parts[3], parts[4]
    else:
        return
    if period not in PERIODS:
        period = "all"
    if scope not in {"c", "g"}:
        scope = "g"
    try:
        page = max(0, min(1000, int(page_raw)))
    except ValueError:
        page = 0
    if category not in VALID:
        return

    is_group = _is_group_chat(query.message)
    if scope == "c" and not is_group:
        scope = "g"
    chat_id = query.message.chat.id if scope == "c" and query.message else None

    user = await ensure_user(update, context)
    offset = page * PAGE_SIZE
    entries = await db(context).leaderboard(
        category,  # type: ignore[arg-type]
        period=period,  # type: ignore[arg-type]
        chat_id=chat_id,
        limit=PAGE_SIZE + 1,
        offset=offset,
        min_games=3 if category == "win_rate" else 1,
    )
    has_more = len(entries) > PAGE_SIZE
    entries = entries[:PAGE_SIZE]
    text = format_leaderboard(
        category,
        entries,
        page,
        period=period,
        lang=user.ui_lang,
    )
    if query.message:
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=leaderboard_page_keyboard(
                category,
                page,
                has_more,
                period=period,
                scope=scope,
                is_group=is_group,
                lang=user.ui_lang,
            ),
        )


def _digest_lines(entries) -> list[str]:
    if not entries:
        return ["<i>No games yet.</i>\n"]
    lines = []
    for e in entries:
        name = html.escape(e.display_name)
        lines.append(f"{e.rank}. <b>{name}</b> - <code>{e.correct}W/{e.total}G</code>\n")
    return lines


async def build_daily_digest(database) -> str | None:
    daily = await database.leaderboard("correct_guess", period="day", limit=3)
    weekly = await database.leaderboard("correct_guess", period="week", limit=3)
    if not daily and not weekly:
        return None
    lines = ["<b>🏆 Leaderboards</b>\n", "<b>📅 Today - top correct guesses</b>"]
    lines.extend(_digest_lines(daily))
    lines.extend(["\n<b>🗓 This week - top correct guesses</b>"])
    lines.extend(_digest_lines(weekly))
    lines.append("\n<i>Play now with /play!</i>")
    return "\n".join(lines)


def register(app: Application) -> None:
    app.add_handler(CommandHandler(["leaderboard", "lead", "top"], cmd_leaderboard))
    app.add_handler(CallbackQueryHandler(lead_callback, pattern=r"^lead:"))
