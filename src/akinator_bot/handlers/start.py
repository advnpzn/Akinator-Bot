"""/start /help and main menu callbacks."""

from __future__ import annotations

import html
import logging

from telegram import Update
from telegram.constants import ChatType, ParseMode
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from akinator_bot.handlers.common import (
    challenge_code,
    challenge_creator,
    db,
    display_name,
    ensure_user,
)
from akinator_bot.i18n import t
from akinator_bot.keyboards import challenge_keyboard, start_keyboard

logger = logging.getLogger(__name__)


def _is_group(update: Update) -> bool:
    chat = update.effective_chat
    return bool(chat and chat.type in (ChatType.GROUP, ChatType.SUPERGROUP))


def _start_screen(update: Update, context: ContextTypes.DEFAULT_TYPE, lang: str) -> dict:
    bot_user = context.bot.username or "bot"
    name = html.escape(display_name(update.effective_user))
    return {
        "text": t(lang, "START_MSG", name=name, bot=bot_user),
        "parse_mode": ParseMode.HTML,
        "reply_markup": start_keyboard(bot_user, lang),
    }


async def _send_challenge(
    update: Update, context: ContextTypes.DEFAULT_TYPE, creator_id: int, lang: str
) -> None:
    creator = await db(context).get_user(creator_id)
    if creator is None:
        await update.message.reply_text(t(lang, "CHALLENGE_UNKNOWN"))
        return
    last_game = await db(context).get_last_finished_game(creator_id)
    if last_game and last_game.get("status") == "correct":
        record = f"✅ {int(last_game.get('questions') or 0)} questions"
    elif last_game and last_game.get("status") == "wrong":
        record = f"❌ {int(last_game.get('questions') or 0)} questions"
    else:
        record = t(lang, "CHALLENGE_NO_RECORD")
    text = t(
        lang,
        "CHALLENGE_TITLE",
        name=html.escape(creator.display_name),
        record=html.escape(record),
    )
    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=challenge_keyboard(challenge_code(context, creator_id), lang),
    )


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    user = await ensure_user(update, context)
    lang = user.ui_lang
    if user.is_banned:
        await update.message.reply_text(t(lang, "BANNED"))
        return
    arg = context.args[0].lower() if context.args else ""
    if arg.startswith("challenge_"):
        creator_id = challenge_creator(context, arg.removeprefix("challenge_"))
        if creator_id is not None:
            await _send_challenge(update, context, creator_id, lang)
            return
    await update.message.reply_text(**_start_screen(update, context, lang))
    # deep-link: /start play
    if arg in {"play", "game"}:
        from akinator_bot.handlers.play import start_game_message

        await start_game_message(update, context)
    elif arg == "history":
        from akinator_bot.handlers.history import send_history

        await send_history(update, context)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    user = await ensure_user(update, context)
    bot_user = context.bot.username or "bot"
    await update.message.reply_text(
        t(user.ui_lang, "HELP_MSG", bot=bot_user),
        parse_mode=ParseMode.HTML,
    )


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    action = query.data.split(":", 1)[-1]
    if query.inline_message_id:
        # Inline games have no chat to reply in, so continue in the bot's own chat.
        await query.answer(url=f"https://t.me/{context.bot.username}?start={action}")
        return
    await query.answer()
    if not update.effective_user:
        return
    user_row = await ensure_user(update, context)
    lang = user_row.ui_lang

    if action == "home":
        await query.edit_message_text(**_start_screen(update, context, lang))
        return
    if action == "play":
        from akinator_bot.handlers.play import start_game_from_callback

        await start_game_from_callback(update, context)
        return
    if action == "lead":
        from akinator_bot.handlers.leaderboard import show_leaderboard_intro

        if query.message:
            await show_leaderboard_intro(
                query.message,
                edit=True,
                lang=lang,
                is_group=_is_group(update),
            )
        return
    if action == "me":
        from akinator_bot.handlers.settings import send_me

        await send_me(update, context, edit=True)
        return
    if action == "history":
        from akinator_bot.handlers.history import send_history

        await send_history(update, context, edit=True)
        return
    if action == "lang":
        from akinator_bot.handlers.settings import show_language

        await show_language(update, context, edit=True)
        return
    if action == "theme":
        from akinator_bot.handlers.settings import show_theme

        await show_theme(update, context, edit=True)
        return
    if action == "child":
        from akinator_bot.handlers.settings import show_childmode

        await show_childmode(update, context, edit=True)
        return


def register(app: Application) -> None:
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CallbackQueryHandler(menu_callback, pattern=r"^menu:"))
