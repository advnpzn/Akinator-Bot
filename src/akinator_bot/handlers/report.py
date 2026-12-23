"""User-submitted error reports."""

from __future__ import annotations

import html
import json
import logging
import time
from contextlib import suppress

from telegram import Update
from telegram.constants import ParseMode
from telegram.error import Forbidden
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from akinator_bot import strings
from akinator_bot.handlers.common import db, display_name, settings
from akinator_bot.handlers.pending import clear_pending, set_pending
from akinator_bot.i18n import t

logger = logging.getLogger(__name__)

REPORT_COOLDOWN_SECONDS = 60
REPORT_MAX_LENGTH = 1000


async def _ui_lang(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    user = update.effective_user
    if not user:
        return "en"
    row = await db(context).get_user(user.id)
    return row.ui_lang if row else "en"


async def _refuse_banned(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> bool:
    row = await db(context).get_user(user_id)
    if row is None or not row.is_banned:
        return False
    with suppress(Forbidden):  # They never opened the bot, or blocked it.
        await context.bot.send_message(chat_id=user_id, text=t(row.ui_lang, "BANNED"))
    return True


async def _prompt_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    chat = update.effective_chat
    user = update.effective_user
    if not user:
        return
    lang = await _ui_lang(update, context)
    prompt = t(lang, "REPORT_PROMPT")
    if chat and chat.type == "private" and message:
        target_chat_id = chat.id
        await message.reply_text(prompt)
    else:
        target_chat_id = user.id
        try:
            await context.bot.send_message(chat_id=target_chat_id, text=prompt)
        except Exception:
            if message:
                await message.reply_text(t(lang, "REPORT_PRIVATE_ONLY"))
            return
    set_pending(context, user.id, kind="report", chat_id=target_chat_id)


async def cmd_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    if await _refuse_banned(context, update.effective_user.id):
        return
    args = context.args or []
    if args:
        if args[0].lower() == "cancel":
            clear_pending(context, update.effective_user.id)
            await update.message.reply_text(t(await _ui_lang(update, context), "REPORT_CANCELLED"))
            return
        await submit_report_text(update, context, " ".join(args))
        return
    await _prompt_report(update, context)


async def report_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    user = update.effective_user
    if not query or not query.data or not user:
        return
    await query.answer()
    if query.data != "report:new" or await _refuse_banned(context, user.id):
        return
    lang = await _ui_lang(update, context)
    try:
        await context.bot.send_message(chat_id=user.id, text=t(lang, "REPORT_PROMPT"))
    except Exception:
        if query.message:
            await query.message.reply_text(t(lang, "REPORT_PRIVATE_ONLY"))
        return
    set_pending(context, user.id, kind="report", chat_id=user.id)


async def submit_report_text(
    update: Update, context: ContextTypes.DEFAULT_TYPE, raw_text: str
) -> None:
    user = update.effective_user
    message = update.message
    if not user or not message or await _refuse_banned(context, user.id):
        return
    row = await db(context).get_user(user.id)
    lang = row.ui_lang if row else "en"
    text = raw_text.strip()
    if not text:
        await message.reply_text(t(lang, "REPORT_EMPTY"))
        return
    if len(text) > REPORT_MAX_LENGTH:
        await message.reply_text(t(lang, "REPORT_TOO_LONG", limit=REPORT_MAX_LENGTH))
        return

    last_reports: dict[int, float] = context.application.bot_data.setdefault("report_last", {})
    now = time.monotonic()
    for user_id, timestamp in list(last_reports.items()):
        if now - timestamp > REPORT_COOLDOWN_SECONDS * 4:
            last_reports.pop(user_id, None)
    previous = last_reports.get(user.id)
    if previous is not None and now - previous < REPORT_COOLDOWN_SECONDS:
        wait = max(1, int(REPORT_COOLDOWN_SECONDS - (now - previous)))
        await message.reply_text(t(lang, "REPORT_COOLDOWN", seconds=wait))
        return

    controller = context.application.bot_data.get("controller")
    last_errors = getattr(controller, "last_errors", None)
    error_context = last_errors.pop(user.id, None) if isinstance(last_errors, dict) else None
    category = "user"
    context_json: str | None = None
    if isinstance(error_context, dict) and error_context:
        category = str(error_context.get("category") or "user")
        context_json = json.dumps(error_context, ensure_ascii=False)

    report_id = await db(context).add_report(
        user.id,
        text,
        category=category,
        context=context_json,
    )
    last_reports[user.id] = now
    await message.reply_text(t(lang, "REPORT_SENT", report_id=report_id))

    admin_text = strings.REPORT_ADMIN_NOTICE.format(
        report_id=report_id,
        name=html.escape(display_name(user)),
        user_id=user.id,
        message=html.escape(text[:500]),
    )
    for admin_id in settings(context).admin_ids:
        if admin_id == user.id:
            continue
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=admin_text,
                parse_mode=ParseMode.HTML,
            )
        except Exception as exc:
            logger.warning(
                "Could not notify admin %s about report #%s: %s",
                admin_id,
                report_id,
                type(exc).__name__,
            )


def register(app: Application) -> None:
    app.add_handler(CommandHandler("report", cmd_report))
    app.add_handler(CallbackQueryHandler(report_callback, pattern=r"^report:"))
