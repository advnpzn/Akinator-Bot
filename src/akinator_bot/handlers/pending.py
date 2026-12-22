"""Single pending-text input dispatcher for reports and admin prompts."""

from __future__ import annotations

import time
from typing import Any

from telegram import Update
from telegram.ext import Application, ContextTypes, MessageHandler, filters

PENDING_KEY = "pending_inputs"
DEFAULT_TTL_SECONDS = 300


def _store(context: ContextTypes.DEFAULT_TYPE) -> dict[int, dict[str, Any]]:
    return context.application.bot_data.setdefault(PENDING_KEY, {})


def _prune(store: dict[int, dict[str, Any]], now: float) -> None:
    for user_id, item in list(store.items()):
        if now - item["ts"] > item["ttl"]:
            store.pop(user_id, None)


def set_pending(
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    *,
    kind: str,
    chat_id: int,
    ttl: int = DEFAULT_TTL_SECONDS,
    data: dict[str, Any] | None = None,
) -> None:
    now = time.monotonic()
    store = _store(context)
    _prune(store, now)
    store[user_id] = {
        "kind": kind,
        "ts": now,
        "ttl": ttl,
        "chat_id": chat_id,
        "data": data or {},
    }


def clear_pending(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    _store(context).pop(user_id, None)


def take_pending(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> dict[str, Any] | None:
    now = time.monotonic()
    store = _store(context)
    _prune(store, now)
    return store.pop(user_id, None)


async def _clear_on_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    message = update.message
    if not user or not message or not message.text:
        return
    parts = message.text.split(maxsplit=1)
    command = parts[0].split("@", 1)[0].lower()
    if len(parts) == 1 and command in {
        "/report",
        "/broadcast",
        "/maintenance",
        "/schedule",
        "/wrapped",
    }:
        return
    clear_pending(context, user.id)


async def handle_pending_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    message = update.message
    chat = update.effective_chat
    if not user or not message or not message.text or not chat:
        return
    if chat.type != "private":
        return
    item = take_pending(context, user.id)
    if item is None:
        return
    data = item.get("data") or {}
    if item["kind"] == "report":
        from akinator_bot.handlers.report import submit_report_text

        await submit_report_text(update, context, message.text)
    elif item["kind"] in {"broadcast", "maintenance"}:
        from akinator_bot.handlers.admin import receive_admin_text

        await receive_admin_text(update, context, item["kind"], message.text)
    elif item["kind"] == "report_reply":
        from akinator_bot.handlers.admin import receive_report_reply

        await receive_report_reply(update, context, data, message.text)
    elif item["kind"] == "find_user":
        from akinator_bot.handlers.admin import receive_find_user_text

        await receive_find_user_text(update, context, message.text)
    elif item["kind"] == "schedule_time":
        from akinator_bot.handlers.admin import receive_schedule_text

        await receive_schedule_text(update, context, data, message.text)
    elif item["kind"] == "wrapped_year":
        from akinator_bot.handlers.admin import receive_wrapped_year

        await receive_wrapped_year(update, context, message.text)


def register(app: Application) -> None:
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE,
            handle_pending_text,
        )
    )
    app.add_handler(
        MessageHandler(filters.COMMAND & filters.ChatType.PRIVATE, _clear_on_command),
        group=1,
    )
