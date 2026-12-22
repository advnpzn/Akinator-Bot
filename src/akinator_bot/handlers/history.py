"""Recent game history."""

from __future__ import annotations

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes

from akinator_bot.handlers.common import db, ensure_user
from akinator_bot.i18n import t
from akinator_bot.keyboards import back_keyboard
from akinator_bot.presentation import escaped


async def render_history_text(database, user_id: int, lang: str = "en") -> str:
    rows = await database.list_user_games(user_id, limit=8)
    lines = [t(lang, "HISTORY_TITLE")]
    if not rows:
        lines.append(t(lang, "HISTORY_EMPTY"))
        return "".join(lines)
    for row in rows:
        # Unfinished games store their phase, such as a guess waiting for an answer.
        status = str(row.get("status") or "failed") if row.get("finished_at") else "playing"
        # Games from before names were stored keep the plain status.
        status_text = (
            f"✅ <b>{escaped(row['guess'], 100)}</b>"
            if row.get("guess")
            else t(lang, f"GAME_STATUS_{status}")
        )
        when = str(row.get("started_at") or "")[:16].replace("T", " ")
        lines.append(
            t(
                lang,
                "HISTORY_LINE",
                icon="🎮",
                when=when,
                status=status_text,
                questions=int(row.get("questions") or 0),
            )
        )
    return "".join(lines)


async def send_history(
    update: Update, context: ContextTypes.DEFAULT_TYPE, *, edit: bool = False
) -> None:
    user = await ensure_user(update, context)
    text = await render_history_text(db(context), user.user_id, user.ui_lang)
    markup = back_keyboard(user.ui_lang)
    message = update.callback_query.message if update.callback_query else None
    # A finished game is a photo; Telegram cannot turn it into a text message.
    if edit and message and not getattr(message, "photo", None):
        await update.callback_query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )
    elif update.message:
        # In a group, anyone could tap Back and replace this player's history.
        await update.message.reply_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=markup if update.message.chat.type == "private" else None,
        )
    elif message:
        await message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def cmd_history(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await send_history(update, context)


def register(app: Application) -> None:
    app.add_handler(CommandHandler("history", cmd_history))
