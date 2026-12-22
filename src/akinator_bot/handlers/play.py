"""Telegram transport for the shared game controller."""

from __future__ import annotations

from contextlib import suppress

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from akinator_bot.handlers.common import (
    challenge_creator,
    ensure_user,
    sessions,
    topic_id,
    ui_lang,
)
from akinator_bot.i18n import t
from akinator_bot.keyboards import play_again_keyboard, running_game_keyboard
from akinator_bot.sessions import ActiveGameError, AdmissionError, GameSession


def controller(context):
    return context.application.bot_data["controller"]


async def start_game_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    *,
    challenge_from: int | None = None,
) -> None:
    if not update.effective_chat or not update.effective_user:
        return
    user = await ensure_user(update, context)
    place = {"chat_id": update.effective_chat.id, "message_thread_id": topic_id(update)}
    ctl = controller(context)
    try:
        session = await ctl.admit(user, **place, challenge_from=challenge_from)
    except AdmissionError as exc:
        running = sessions(context).get_user_session(user.user_id)
        offer = running if isinstance(exc, ActiveGameError) else None
        await context.bot.send_message(
            **place,
            text=t(user.ui_lang, exc.key),
            reply_markup=offer and running_game_keyboard(offer.session_id, user.ui_lang),
        )
        return
    await ctl.start(context.bot, session)


async def start_game_from_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await start_game_message(update, context)


async def cmd_play(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await start_game_message(update, context)


async def challenge_play_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data or not update.effective_user:
        return
    creator_id = challenge_creator(context, query.data.removeprefix("chp:"))
    if creator_id is None:
        lang = await ui_lang(update, context)
        await query.answer(t(lang, "CHALLENGE_UNKNOWN"), show_alert=True)
        return
    await query.answer()
    await start_game_message(update, context, challenge_from=creator_id)


async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_user or not update.message:
        return
    lang = await ui_lang(update, context)
    session = sessions(context).get_user_session(update.effective_user.id)
    if session is None:
        await update.message.reply_text(t(lang, "GAME_EXPIRED"))
        return
    await controller(context).cancel(context.bot, session)
    await update.message.reply_text(t(lang, "CANCEL_CAPTION"))


async def refuse_tap(update: Update, context, session: GameSession | None) -> None:
    """Say whether the tapped game is over or belongs to somebody else."""
    lang = await ui_lang(update, context)
    if session is not None and session.user_id != update.effective_user.id:
        text = t(lang, "NOT_YOUR_GAME", bot=context.bot.username)
    else:
        text = t(lang, "GAME_EXPIRED")
    await update.callback_query.answer(text, show_alert=True)


async def old_button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Game buttons from earlier versions, whose data nothing else reads."""
    await refuse_tap(update, context, None)


async def running_game_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Continue or cancel, from the message /play sends during a live game."""
    query = update.callback_query
    if not query or not query.data or not query.message or not update.effective_user:
        return
    _, choice, session_id = query.data.split(":")
    session = sessions(context).get(session_id)
    # Forged button data could name any message; act only on the prompt itself.
    markup = getattr(query.message, "reply_markup", None)
    is_prompt = markup is not None and any(
        button.callback_data == query.data for row in markup.inline_keyboard for button in row
    )
    if session is None or session.user_id != update.effective_user.id or not is_prompt:
        await refuse_tap(update, context, session)
        return
    with suppress(TelegramError):  # A late tap must still continue or cancel.
        await query.answer()
    if choice == "c":
        await controller(context).resume(
            context.bot, session, query.message.chat.id, topic_id(update)
        )
        with suppress(TelegramError):
            await query.delete_message()
        return
    await controller(context).cancel(context.bot, session)
    await query.edit_message_text(
        t(session.ui_lang, "CANCEL_CAPTION"), reply_markup=play_again_keyboard(session.ui_lang)
    )


async def owned_session(update: Update, context) -> GameSession | None:
    """The tapped game if this is its player and its board; otherwise tell them why not."""
    query = update.callback_query
    session = sessions(context).get(query.data.split(":")[1])
    if session is not None and session.user_id == update.effective_user.id:
        # A copied button must never redirect a game to another message.
        if session.is_inline:
            on_board = query.inline_message_id == session.inline_message_id
        else:
            on_board = query.message is not None and (
                (query.message.chat_id, query.message.message_id)
                == (session.chat_id, session.message_id)
            )
        if on_board:
            return session
    await refuse_tap(update, context, session)
    return None


async def action_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    session = await owned_session(update, context)
    if session is None:
        return
    kind, _, revision, choice = query.data.split(":")
    # Stop the spinner before upstream calls; subsequent errors appear in the
    # shared game screen rather than trying to answer an expired callback.
    await query.answer()
    await controller(context).action(
        context.bot, session, int(revision), choice, confirm=kind == "w"
    )


async def cancel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    session = await owned_session(update, context)
    if session is None:
        return
    await query.answer()
    await controller(context).cancel(context.bot, session)


def register(app: Application) -> None:
    app.add_handler(CommandHandler("play", cmd_play))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    app.add_handler(
        CallbackQueryHandler(action_callback, pattern=r"^(a:\w+:[0-9]+:[0-4b]|w:\w+:[0-9]+:[yn])$")
    )
    app.add_handler(CallbackQueryHandler(cancel_callback, pattern=r"^x:\w+$"))
    app.add_handler(CallbackQueryHandler(running_game_callback, pattern=r"^g:[cx]:\w+$"))
    app.add_handler(CallbackQueryHandler(challenge_play_callback, pattern=r"^chp:"))
