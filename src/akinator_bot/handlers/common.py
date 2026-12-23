"""Shared handler helpers."""

from __future__ import annotations

import hashlib
import hmac
from contextlib import suppress
from typing import TYPE_CHECKING

from telegram import CallbackQuery, Update, User
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from akinator_bot.config import Settings
from akinator_bot.db import Database
from akinator_bot.game import GameService
from akinator_bot.sessions import SessionManager

if TYPE_CHECKING:
    pass


def db(context: ContextTypes.DEFAULT_TYPE) -> Database:
    return context.application.bot_data["db"]


def sessions(context: ContextTypes.DEFAULT_TYPE) -> SessionManager:
    return context.application.bot_data["sessions"]


def games(context: ContextTypes.DEFAULT_TYPE) -> GameService:
    return context.application.bot_data["games"]


def settings(context: ContextTypes.DEFAULT_TYPE) -> Settings:
    return context.application.bot_data["settings"]


async def ensure_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user is None:
        raise RuntimeError("No effective user")
    cfg = settings(context)
    return await db(context).ensure_user(
        user.id,
        first_name=user.first_name,
        last_name=user.last_name,
        username=user.username,
        language_code=user.language_code,
        default_aki_lang=cfg.default_language,
        default_child_mode=cfg.default_child_mode,
        default_theme=cfg.game_theme,
    )


async def ui_lang(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """The language of someone who may not have used the bot yet."""
    user = update.effective_user
    row = await db(context).get_user(user.id) if user else None
    return row.ui_lang if row else "en"


async def stop_spinner(query: CallbackQuery, text: str | None = None) -> None:
    """Telegram refuses this for a tap that waited too long, but the tap still counts."""
    with suppress(TelegramError):
        await query.answer(text)


def challenge_code(context: ContextTypes.DEFAULT_TYPE, creator_id: int) -> str:
    """Signed, so only a link its creator shared can name them or notify them."""
    key = settings(context).bot_token.encode()
    signature = hmac.new(key, f"challenge:{creator_id}".encode(), hashlib.sha256).hexdigest()
    return f"{creator_id}_{signature[:16]}"


def challenge_creator(context: ContextTypes.DEFAULT_TYPE, code: str) -> int | None:
    raw = code.partition("_")[0]
    if not (raw.isascii() and raw.isdigit()):
        return None
    expected = challenge_code(context, int(raw))
    return int(raw) if hmac.compare_digest(code.encode(), expected.encode()) else None


def topic_id(update: Update) -> int | None:
    """The forum topic the user wrote in; None outside topics."""
    message = update.effective_message
    return message.message_thread_id if getattr(message, "is_topic_message", False) else None


def display_name(user: User | None) -> str:
    if user is None:
        return "player"
    return user.first_name or user.username or str(user.id)
