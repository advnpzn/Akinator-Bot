"""Rate-limited admin broadcasts with per-user failure handling."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from telegram.error import Forbidden, RetryAfter

from akinator_bot.db import Database

logger = logging.getLogger(__name__)

_HTML_TAG = re.compile(
    r"</?(?:b|strong|i|em|u|ins|s|strike|del|a|code|pre|blockquote|span|tg-spoiler|tg-emoji)"
    r"(?:\s[^>]*)?>",
    re.IGNORECASE,
)


def detect_parse_mode(text: str) -> str | None:
    """Use Telegram HTML parsing only when the message contains known tags."""
    return "HTML" if _HTML_TAG.search(text) else None


@dataclass(slots=True)
class BroadcastResult:
    broadcast_id: int
    total: int
    sent: int
    blocked: int
    failed: int
    status: str


def _retry_seconds(exc: RetryAfter) -> float:
    retry_after = exc.retry_after
    if isinstance(retry_after, timedelta):
        value = retry_after.total_seconds()
    else:
        value = float(retry_after)
    return max(0.0, min(value, 60.0))


async def _send_to_user(bot: Any, user_id: int, message: str, parse_mode: str | None) -> None:
    for attempt in range(2):
        try:
            kwargs: dict[str, Any] = {"chat_id": user_id, "text": message}
            if parse_mode:
                kwargs["parse_mode"] = parse_mode
            await bot.send_message(**kwargs)
            return
        except RetryAfter as exc:
            if attempt:
                raise
            await asyncio.sleep(_retry_seconds(exc))


async def deliver_broadcast(
    bot: Any,
    database: Database,
    *,
    admin_id: int,
    message: str,
    kind: str = "broadcast",
    parse_mode: str | None = None,
    target: str = "all",
) -> BroadcastResult:
    if parse_mode is None:
        parse_mode = detect_parse_mode(message)
    user_ids = await database.list_user_ids(target)
    total = len(user_ids)
    broadcast_id = await database.create_broadcast(admin_id, kind, message, total, target=target)
    sent = blocked = failed = 0
    status = "completed"
    try:
        for user_id in user_ids:
            try:
                await _send_to_user(bot, user_id, message, parse_mode)
                sent += 1
            except Forbidden:
                blocked += 1
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                failed += 1
                logger.warning(
                    "Broadcast #%s failed for user %s: %s",
                    broadcast_id,
                    user_id,
                    type(exc).__name__,
                )
    except asyncio.CancelledError:
        status = "interrupted"
        raise
    finally:
        await database.finish_broadcast(
            broadcast_id,
            status,
            total=total,
            sent=sent,
            blocked=blocked,
            failed=failed,
        )
    result = BroadcastResult(
        broadcast_id=broadcast_id,
        total=total,
        sent=sent,
        blocked=blocked,
        failed=failed,
        status=status,
    )
    logger.info(
        "Broadcast #%s (%s) completed: total=%s sent=%s blocked=%s failed=%s",
        broadcast_id,
        kind,
        total,
        sent,
        blocked,
        failed,
    )
    return result


async def deliver_personalized_broadcast(
    bot: Any,
    database: Database,
    *,
    admin_id: int,
    messages: list[tuple[int, str]],
    kind: str = "wrapped",
    note: str = "",
) -> BroadcastResult:
    total = len(messages)
    broadcast_id = await database.create_broadcast(
        admin_id,
        kind,
        note or kind,
        total,
        target="personalized",
    )
    sent = blocked = failed = 0
    status = "completed"
    try:
        for user_id, text in messages:
            try:
                parse_mode = detect_parse_mode(text)
                await _send_to_user(bot, user_id, text, parse_mode)
                sent += 1
            except Forbidden:
                blocked += 1
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                failed += 1
                logger.warning(
                    "Personalized broadcast #%s failed for user %s: %s",
                    broadcast_id,
                    user_id,
                    type(exc).__name__,
                )
    except asyncio.CancelledError:
        status = "interrupted"
        raise
    finally:
        await database.finish_broadcast(
            broadcast_id,
            status,
            total=total,
            sent=sent,
            blocked=blocked,
            failed=failed,
        )
    result = BroadcastResult(
        broadcast_id=broadcast_id,
        total=total,
        sent=sent,
        blocked=blocked,
        failed=failed,
        status=status,
    )
    logger.info(
        "Personalized broadcast #%s (%s) completed: total=%s sent=%s blocked=%s failed=%s",
        broadcast_id,
        kind,
        total,
        sent,
        blocked,
        failed,
    )
    return result


def schedule_broadcast(
    app: Any,
    bot: Any,
    *,
    admin_id: int,
    message: str,
    kind: str = "broadcast",
    parse_mode: str | None = None,
    target: str = "all",
) -> asyncio.Task[BroadcastResult]:
    database: Database = app.bot_data["db"]
    tasks: set[asyncio.Task[Any]] = app.bot_data.setdefault("background_tasks", set())

    async def runner() -> BroadcastResult:
        result = await deliver_broadcast(
            bot,
            database,
            admin_id=admin_id,
            message=message,
            kind=kind,
            parse_mode=parse_mode,
            target=target,
        )
        if admin_id > 0:
            summary = (
                f"Broadcast #{result.broadcast_id} ({kind}) completed.\n"
                f"Sent: {result.sent}\nBlocked: {result.blocked}\n"
                f"Failed: {result.failed}\nTotal: {result.total}\nTarget: {target}"
            )
            try:
                await bot.send_message(chat_id=admin_id, text=summary)
            except Exception as exc:
                logger.warning("Could not notify admin about broadcast: %s", type(exc).__name__)
        return result

    task = asyncio.create_task(runner(), name=f"broadcast-{kind}")
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return task
