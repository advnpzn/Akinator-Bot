"""Telegram handlers package."""

from __future__ import annotations

from telegram.ext import Application

from akinator_bot.handlers import (
    admin,
    history,
    inline,
    leaderboard,
    pending,
    play,
    report,
    settings,
    start,
)


def register_handlers(app: Application) -> None:
    start.register(app)
    settings.register(app)
    history.register(app)
    play.register(app)
    leaderboard.register(app)
    inline.register(app)
    report.register(app)
    admin.register(app)
    pending.register(app)
