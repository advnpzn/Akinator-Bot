"""Inline invitations are stateless; a session is allocated only on Start."""

from __future__ import annotations

import uuid
from contextlib import suppress

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InlineQueryResultsButton,
    InputTextMessageContent,
    LinkPreviewOptions,
    Update,
)
from telegram.error import TelegramError
from telegram.ext import Application, CallbackQueryHandler, ContextTypes, InlineQueryHandler

from akinator_bot import strings
from akinator_bot.handlers.common import challenge_code, db, ensure_user, ui_lang
from akinator_bot.handlers.play import controller, old_button_callback
from akinator_bot.i18n import t
from akinator_bot.keyboards import inline_start_keyboard
from akinator_bot.presentation import escaped
from akinator_bot.sessions import AdmissionError


async def inline_query(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.inline_query
    owner = update.effective_user
    if not query or not owner:
        return
    user = await ensure_user(update, context)
    lang = user.ui_lang
    if query.query.strip().lower().startswith("result"):
        bot_username = context.bot.username or "bot"
        code = challenge_code(context, owner.id)
        challenge_url = f"https://t.me/{bot_username}?start=challenge_{code}"
        play_url = f"https://t.me/{bot_username}?start=play"
        text = t(
            lang,
            "SHARE_RESULT_TEXT",
            total=user.total_guess,
            correct=user.correct_guess,
            win_rate=user.win_rate,
            current_streak=user.current_streak,
            longest_streak=user.longest_streak,
        )
        last_game = await db(context).get_last_finished_game(owner.id)
        if last_game and last_game["guess"]:
            text = (
                t(lang, "AKI_GUESSED", name=escaped(last_game["guess"], 200))
                + f" ({t(lang, 'LEAD_TITLE_total_questions')}: {last_game['questions']})\n\n"
                + text
            )
        await query.answer(
            [
                InlineQueryResultArticle(
                    id=uuid.uuid4().hex,
                    title=t(lang, "SHARE_RESULT_TITLE"),
                    description=t(lang, "SHARE_RESULT_DESC"),
                    input_message_content=InputTextMessageContent(
                        text,
                        parse_mode="HTML",
                        link_preview_options=LinkPreviewOptions(is_disabled=True),
                    ),
                    reply_markup=InlineKeyboardMarkup(
                        [
                            [
                                InlineKeyboardButton(
                                    t(lang, "CHALLENGE_BUTTON"), url=challenge_url
                                ),
                                InlineKeyboardButton(t(lang, "PLAY_BUTTON"), url=play_url),
                            ]
                        ]
                    ),
                )
            ],
            cache_time=0,
            is_personal=True,
        )
        return
    label = (
        "@" + escaped(owner.username) if owner.username else escaped(owner.first_name or "player")
    )
    await query.answer(
        [
            InlineQueryResultArticle(
                id=uuid.uuid4().hex,
                title=strings.INLINE_TITLE,
                description=strings.INLINE_DESC,
                input_message_content=InputTextMessageContent(
                    strings.INLINE_START_TEXT.format(owner=label),
                    parse_mode="HTML",
                    link_preview_options=LinkPreviewOptions(is_disabled=True),
                ),
                reply_markup=inline_start_keyboard("pending", owner.id),
            )
        ],
        cache_time=5,
        is_personal=True,
        button=InlineQueryResultsButton(text="Open bot", start_parameter="inline"),
    )


async def inline_start_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data or not update.effective_user or not query.inline_message_id:
        return
    _, state, owner_id = query.data.split(":")
    if int(owner_id) != update.effective_user.id:
        lang = await ui_lang(update, context)
        text = t(lang, "NOT_YOUR_GAME", bot=context.bot.username)
        await query.answer(text, show_alert=True)
        return
    user = await ensure_user(update, context)
    # Only the stateless invitation creates a game. Old bound session IDs must
    # never resurrect expired games.
    if state != "pending":
        await query.answer(t(user.ui_lang, "INVITE_USED"), show_alert=True)
        return
    ctl = controller(context)
    try:
        session = await ctl.admit(user, inline_message_id=query.inline_message_id)
    except AdmissionError as exc:
        await query.answer(t(user.ui_lang, exc.key), show_alert=True)
        return
    with suppress(TelegramError):  # A spinner that won't stop must not cost the game.
        await query.answer()
    await ctl.start(context.bot, session)


def register(app: Application) -> None:
    app.add_handler(InlineQueryHandler(inline_query))
    app.add_handler(CallbackQueryHandler(inline_start_callback, pattern=r"^is:\w+:[0-9]+$"))
    # Last, so it gets only what no game handler accepted.
    app.add_handler(CallbackQueryHandler(old_button_callback, pattern=r"^(a|w|is):"))
