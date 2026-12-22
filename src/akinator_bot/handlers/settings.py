"""Language, theme, child mode, UI language, /me."""

from __future__ import annotations

import html
import logging

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from akinator_bot import i18n, strings
from akinator_bot.handlers.common import db, ensure_user
from akinator_bot.i18n import t
from akinator_bot.keyboards import (
    childmode_keyboard,
    language_keyboard,
    theme_keyboard,
    ui_language_keyboard,
)
from akinator_bot.themes import normalize_theme, theme_label, themes_for_language

logger = logging.getLogger(__name__)


async def cmd_me(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await send_me(update, context, edit=False)


async def send_me(update: Update, context: ContextTypes.DEFAULT_TYPE, *, edit: bool) -> None:
    user_row = await ensure_user(update, context)
    ui = user_row.ui_lang
    theme = normalize_theme(user_row.aki_theme, user_row.aki_lang)
    text = t(
        ui,
        "ME_MSG",
        name=html.escape(user_row.first_name or "-"),
        username=html.escape(user_row.username or "-"),
        user_id=user_row.user_id,
        lang=strings.AKI_LANG_CODE.get(user_row.aki_lang, user_row.aki_lang),
        theme=theme_label(theme),
        child="on" if user_row.child_mode else "off",
        ui_lang=i18n.ui_lang_label(ui),
        total=user_row.total_guess,
        correct=user_row.correct_guess,
        wrong=user_row.wrong_guess,
        unfinished=user_row.unfinished_guess,
        questions=user_row.total_questions,
        win_rate=user_row.win_rate,
        current_streak=user_row.current_streak,
        longest_streak=user_row.longest_streak,
    )
    if edit and update.callback_query and update.callback_query.message:
        await update.callback_query.edit_message_text(text, parse_mode=ParseMode.HTML)
    elif update.message:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML)
    elif update.callback_query:
        await update.callback_query.message.reply_text(  # type: ignore[union-attr]
            text, parse_mode=ParseMode.HTML
        )


async def cmd_language(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await show_language(update, context, edit=False)


async def show_language(update: Update, context: ContextTypes.DEFAULT_TYPE, *, edit: bool) -> None:
    user_row = await ensure_user(update, context)
    text = t(
        user_row.ui_lang,
        "LANG_MSG",
        lang=strings.AKI_LANG_CODE.get(user_row.aki_lang, user_row.aki_lang),
    )
    markup = language_keyboard(user_row.aki_lang)
    if edit and update.callback_query and update.callback_query.message:
        await update.callback_query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )
    elif update.message:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def set_language(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data or not update.effective_user:
        return
    lang = query.data.split(":", 1)[1]
    if lang not in strings.AKI_LANG_CODE:
        await query.answer(t("en", "UNKNOWN_LANG"), show_alert=True)
        return
    user_row = await ensure_user(update, context)
    await db(context).set_language(update.effective_user.id, lang)
    theme = normalize_theme(user_row.aki_theme, lang)
    if theme != user_row.aki_theme:
        await db(context).set_theme(update.effective_user.id, theme)
    await query.answer(f"{strings.AKI_LANG_CODE[lang]}")
    if query.message:
        await query.edit_message_text(
            f"<b>{strings.AKI_LANG_CODE[lang]}</b>",
            parse_mode=ParseMode.HTML,
        )


async def cmd_theme(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await show_theme(update, context, edit=False)


async def show_theme(update: Update, context: ContextTypes.DEFAULT_TYPE, *, edit: bool) -> None:
    user_row = await ensure_user(update, context)
    available = themes_for_language(user_row.aki_lang)
    current = normalize_theme(user_row.aki_theme, user_row.aki_lang)
    text = t(user_row.ui_lang, "THEME_MSG", theme=theme_label(current))
    markup = theme_keyboard(available, current)
    if edit and update.callback_query and update.callback_query.message:
        await update.callback_query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )
    elif update.message:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def set_theme(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data or not update.effective_user:
        return
    code = query.data.split(":", 1)[1]
    user_row = await ensure_user(update, context)
    available = themes_for_language(user_row.aki_lang)
    if code not in available:
        await query.answer(t(user_row.ui_lang, "UNKNOWN_THEME"), show_alert=True)
        return
    await db(context).set_theme(update.effective_user.id, code)
    await query.answer(f"{theme_label(code)}")
    if query.message:
        await query.edit_message_text(
            t(user_row.ui_lang, "THEME_SET", theme=theme_label(code)),
            parse_mode=ParseMode.HTML,
        )


async def cmd_childmode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await show_childmode(update, context, edit=False)


async def show_childmode(update: Update, context: ContextTypes.DEFAULT_TYPE, *, edit: bool) -> None:
    user_row = await ensure_user(update, context)
    status = "enabled" if user_row.child_mode else "disabled"
    text = t(user_row.ui_lang, "CHILD_MSG", status=status)
    markup = childmode_keyboard(user_row.child_mode, user_row.ui_lang)
    if edit and update.callback_query and update.callback_query.message:
        await update.callback_query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )
    elif update.message:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def set_childmode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data or not update.effective_user:
        return
    enabled = query.data.endswith(":1")
    user_row = await ensure_user(update, context)
    await db(context).set_child_mode(update.effective_user.id, enabled)
    status = "enabled" if enabled else "disabled"
    await query.answer(status)
    if query.message:
        await query.edit_message_text(
            t(user_row.ui_lang, "CHILD_SET", status=status),
            parse_mode=ParseMode.HTML,
        )


async def cmd_uilang(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await show_ui_lang(update, context, edit=False)


async def show_ui_lang(update: Update, context: ContextTypes.DEFAULT_TYPE, *, edit: bool) -> None:
    user_row = await ensure_user(update, context)
    lang = i18n.ui_lang_label(user_row.ui_lang)
    text = t(user_row.ui_lang, "UI_LANG_MSG", lang=html.escape(lang))
    markup = ui_language_keyboard(user_row.ui_lang)
    if edit and update.callback_query and update.callback_query.message:
        await update.callback_query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )
    elif update.message:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def set_ui_lang(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data or not update.effective_user:
        return
    code = query.data.split(":", 1)[1]
    if code not in i18n.UI_LANGUAGES:
        await query.answer(t("en", "UNKNOWN_LANG"), show_alert=True)
        return
    await ensure_user(update, context)
    await db(context).set_ui_lang(update.effective_user.id, code)
    label = i18n.ui_lang_label(code)
    await query.answer(label)
    if query.message:
        await query.edit_message_text(
            t(code, "UI_LANG_SET", lang=html.escape(label)),
            parse_mode=ParseMode.HTML,
        )


def register(app: Application) -> None:
    app.add_handler(CommandHandler("me", cmd_me))
    app.add_handler(CommandHandler("language", cmd_language))
    app.add_handler(CommandHandler("lang", cmd_language))
    app.add_handler(CommandHandler("theme", cmd_theme))
    app.add_handler(CommandHandler("childmode", cmd_childmode))
    app.add_handler(CommandHandler("uilang", cmd_uilang))
    app.add_handler(CallbackQueryHandler(set_language, pattern=r"^lang:"))
    app.add_handler(CallbackQueryHandler(set_theme, pattern=r"^theme:"))
    app.add_handler(CallbackQueryHandler(set_childmode, pattern=r"^child:"))
    app.add_handler(CallbackQueryHandler(set_ui_lang, pattern=r"^uilang:"))
