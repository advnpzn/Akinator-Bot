"""Modern concurrent Telegram Akinator bot."""

from __future__ import annotations

__version__ = "3.4.3"


def main() -> None:
    from akinator_bot.app import run

    run()
