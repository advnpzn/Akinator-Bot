"""Admin panel - rich status, users, reports, broadcasts, schedules."""

from __future__ import annotations

import html
import logging
import re
import secrets
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from akinator_bot import __version__, strings
from akinator_bot.broadcast import detect_parse_mode, schedule_broadcast
from akinator_bot.handlers.common import db, sessions, settings, stop_spinner
from akinator_bot.handlers.pending import set_pending
from akinator_bot.wrapped import (
    build_wrapped_message,
    schedule_wrapped_broadcast,
    year_bounds,
)

logger = logging.getLogger(__name__)

PAGE = 10
REPORT_PAGE = 4
BROADCAST_HISTORY_PAGE = 5
SCHEDULE_PAGE = 5
BROADCAST_MAX_LENGTH = 3500
PENDING_BROADCAST_TTL_SECONDS = 600
_SCHEDULE_RELATIVE = re.compile(r"^(\d+)\s*([mhd])$", re.IGNORECASE)
_SCHEDULE_ABSOLUTE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})$")


def _is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    if not user:
        return False
    chat = update.effective_chat
    return bool(chat and chat.type == "private" and user.id in settings(context).admin_ids)


def _kb_main(open_reports: int = 0, pending_schedule: int = 0) -> InlineKeyboardMarkup:
    reports_label = f"📬 Reports ({open_reports})" if open_reports else "📬 Reports"
    schedule_label = f"🕒 Scheduled ({pending_schedule})" if pending_schedule else "🕒 Scheduled"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📊 Overview", callback_data="adm:ov"),
                InlineKeyboardButton("🧾 Events", callback_data="adm:ev:0"),
            ],
            [
                InlineKeyboardButton("👥 Users", callback_data="adm:users:0"),
                InlineKeyboardButton(reports_label, callback_data="adm:reports:0"),
            ],
            [
                InlineKeyboardButton("📣 Broadcast", callback_data="adm:bcast"),
                InlineKeyboardButton(schedule_label, callback_data="adm:sched:0"),
            ],
            [
                InlineKeyboardButton("📜 History", callback_data="adm:bhist:0"),
                InlineKeyboardButton("📈 API stats", callback_data="adm:api:all"),
            ],
            [
                InlineKeyboardButton("🎁 Wrapped", callback_data="adm:wrap"),
                InlineKeyboardButton("🛠 Maintenance", callback_data="adm:maint"),
            ],
            [
                InlineKeyboardButton("🎮 Sessions", callback_data="adm:sess"),
                InlineKeyboardButton("❌ Close", callback_data="adm:close"),
            ],
        ]
    )


def _kb_back() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("‹ Admin", callback_data="adm:menu")]])


def _truncate(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _pending_broadcasts(context: ContextTypes.DEFAULT_TYPE) -> dict[str, dict[str, Any]]:
    return context.application.bot_data.setdefault("pending_broadcasts", {})


def _prune_pending_broadcasts(store: dict[str, dict[str, Any]]) -> None:
    now = time.monotonic()
    for token, item in list(store.items()):
        if now - item["ts"] > PENDING_BROADCAST_TTL_SECONDS:
            store.pop(token, None)


async def _prompt_admin_input(
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    kind: str,
    prompt: str,
    data: dict[str, Any] | None = None,
) -> None:
    set_pending(
        context,
        user_id,
        kind=kind,
        chat_id=user_id,
        ttl=PENDING_BROADCAST_TTL_SECONDS,
        data=data,
    )
    await context.bot.send_message(chat_id=user_id, text=prompt)


def _target_label(target: str) -> str:
    if target == "all":
        return "All users"
    if target.startswith("active:"):
        return f"Active in last {target.split(':', 1)[1]} days"
    if target.startswith("lang:"):
        code = target.split(":", 1)[1]
        return f"Language: {strings.AKI_LANG_CODE.get(code, code)}"
    if target == "told":
        return "Everyone who got the maintenance notice"
    if target == "personalized":
        return "Personalized"
    return target


def _preview_text(item: dict[str, Any]) -> str:
    template = (
        strings.MAINTENANCE_PREVIEW if item["kind"] == "maintenance" else strings.BROADCAST_PREVIEW
    )
    return template.format(
        total=item["total"],
        target=_target_label(item.get("target", "all")),
        message=item["message"],
    )


def _kb_broadcast(token: str, item: dict[str, Any]) -> InlineKeyboardMarkup:
    target = item.get("target", "all")
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"Send to {item['total']} users", callback_data=f"adm:bcs:{token}"
                ),
                InlineKeyboardButton("Cancel", callback_data=f"adm:bcc:{token}"),
            ],
            [
                InlineKeyboardButton(
                    ("• " if target == "all" else "") + "All",
                    callback_data=f"adm:bt:{token}:all",
                ),
                InlineKeyboardButton(
                    ("• " if target.startswith("active:") else "") + "Active 7d",
                    callback_data=f"adm:bt:{token}:act",
                ),
                InlineKeyboardButton(
                    ("• " if target.startswith("lang:") else "") + "Language",
                    callback_data=f"adm:bt:{token}:lang",
                ),
            ],
            [
                InlineKeyboardButton("🕒 Schedule", callback_data=f"adm:bsc:{token}"),
            ],
        ]
    )


def _kb_target_langs(token: str, current: str) -> InlineKeyboardMarkup:
    codes = list(strings.AKI_LANG_CODE.keys())
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for code in codes:
        label = strings.AKI_LANG_CODE[code]
        if code == current:
            label = f"• {label}"
        row.append(InlineKeyboardButton(label, callback_data=f"adm:bt:{token}:l:{code}"))
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton("‹ Back", callback_data=f"adm:bt:{token}:back")])
    return InlineKeyboardMarkup(rows)


async def _edit_preview(query, item: dict[str, Any], token: str) -> None:
    if query.message:
        await query.edit_message_text(
            _preview_text(item),
            parse_mode=item.get("parse_mode"),
            reply_markup=_kb_broadcast(token, item),
        )


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    if not _is_admin(update, context):
        await update.message.reply_text("Unknown command. Try /help")
        return
    database = db(context)
    open_reports = await database.count_open_reports()
    pending = await database.count_pending_scheduled()
    await update.message.reply_text(
        "🛠 <b>Admin panel</b>\n<i>Monitoring, moderation, and announcements</i>",
        parse_mode=ParseMode.HTML,
        reply_markup=_kb_main(open_reports, pending),
    )


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    if not _is_admin(update, context):
        await query.answer("Nope.", show_alert=True)
        return
    await stop_spinner(query)
    data = query.data
    user = update.effective_user
    if user is None:
        return
    if data == "adm:close":
        if query.message:
            await query.message.delete()
        return
    if data == "adm:menu":
        if query.message:
            database = db(context)
            await query.edit_message_text(
                "🛠 <b>Admin panel</b>\n<i>Monitoring, moderation, and announcements</i>",
                parse_mode=ParseMode.HTML,
                reply_markup=_kb_main(
                    await database.count_open_reports(),
                    await database.count_pending_scheduled(),
                ),
            )
        return
    if data == "adm:ov":
        await _overview(query, context)
        return
    if data == "adm:api" or data.startswith("adm:api:"):
        period = data.rsplit(":", 1)[-1] if ":" in data else "all"
        if period not in {"day", "week", "month", "all"}:
            period = "all"
        await _api_stats(query, context, period)
        return
    if data == "adm:sess":
        n = sessions(context).active_count
        cfg = settings(context)
        if query.message:
            await query.edit_message_text(
                "🎮 <b>Live sessions</b>\n\n"
                f"Active games: <code>{n}</code>\n"
                f"Max games: <code>{cfg.max_concurrent_games}</code>\n"
                f"Max upstream calls: <code>{cfg.max_concurrent_aki_calls}</code>",
                parse_mode=ParseMode.HTML,
                reply_markup=_kb_back(),
            )
        return
    if data.startswith("adm:users:"):
        try:
            page = max(0, min(1000, int(data.rsplit(":", 1)[-1])))
        except ValueError:
            return
        await _users(query, context, page)
        return
    if data == "adm:find":
        await _prompt_admin_input(
            context,
            user.id,
            "find_user",
            "Send the Telegram user ID to manage.",
        )
        return
    if data.startswith("adm:ban:") or data.startswith("adm:unban:"):
        try:
            target_id = int(data.rsplit(":", 1)[-1])
        except ValueError:
            return
        await _set_banned_callback(query, context, target_id, data.startswith("adm:ban:"))
        return
    if data.startswith("adm:ev:"):
        try:
            page = max(0, min(1000, int(data.rsplit(":", 1)[-1])))
        except ValueError:
            return
        await _events(query, context, page)
        return
    if data.startswith("adm:reports:"):
        try:
            page = max(0, min(1000, int(data.rsplit(":", 1)[-1])))
        except ValueError:
            return
        await _reports(query, context, page)
        return
    if data.startswith("adm:rslv:"):
        try:
            report_id = int(data.rsplit(":", 1)[-1])
        except ValueError:
            return
        await db(context).resolve_report(report_id)
        await _reports(query, context, 0)
        return
    if data.startswith("adm:rpl:"):
        try:
            report_id = int(data.rsplit(":", 1)[-1])
        except ValueError:
            return
        await _prompt_admin_input(
            context,
            user.id,
            "report_reply",
            f"Send the reply for report #{report_id}. It will be DM'd to the reporter "
            "and the report marked resolved.",
            {"report_id": report_id},
        )
        return
    if data == "adm:bcast":
        await _prompt_admin_input(context, user.id, "broadcast", strings.BROADCAST_PROMPT)
        return
    if data == "adm:maint":
        await _prompt_admin_input(context, user.id, "maintenance", strings.MAINTENANCE_PROMPT)
        return
    if data == "adm:wrap":
        await _prompt_admin_input(context, user.id, "wrapped_year", strings.WRAPPED_YEAR_PROMPT)
        return
    if data.startswith("adm:wrapok:") or data.startswith("adm:wrapno:"):
        await _handle_wrapped_callback(query, context, data)
        return
    if data.startswith("adm:bt:"):
        await _handle_target_callback(query, context, data)
        return
    if data.startswith("adm:bcs:") or data.startswith("adm:bcc:"):
        await _handle_broadcast_callback(query, context, data)
        return
    if data.startswith("adm:bsc:"):
        token = data.rsplit(":", 1)[-1]
        store = _pending_broadcasts(context)
        _prune_pending_broadcasts(store)
        item = store.get(token)
        if item is None or item["admin_id"] != user.id:
            if query.message:
                await query.edit_message_text(strings.BROADCAST_EXPIRED)
            return
        if query.message:
            await query.edit_message_text(strings.SCHEDULE_PROMPT)
        set_pending(
            context,
            user.id,
            kind="schedule_time",
            chat_id=user.id,
            ttl=PENDING_BROADCAST_TTL_SECONDS,
            data={"token": token},
        )
        return
    if data.startswith("adm:sched:"):
        try:
            page = max(0, min(1000, int(data.rsplit(":", 1)[-1])))
        except ValueError:
            return
        await _scheduled(query, context, page)
        return
    if data.startswith("adm:scancel:"):
        try:
            schedule_id = int(data.rsplit(":", 1)[-1])
        except ValueError:
            return
        await db(context).cancel_scheduled_broadcast(schedule_id)
        await _scheduled(query, context, 0)
        return
    if data.startswith("adm:bhist:"):
        try:
            page = max(0, min(1000, int(data.rsplit(":", 1)[-1])))
        except ValueError:
            return
        await _broadcast_history(query, context, page)
        return


async def _handle_target_callback(query, context: ContextTypes.DEFAULT_TYPE, data: str) -> None:
    parts = data.split(":")
    if len(parts) < 4:
        return
    token = parts[2]
    choice = ":".join(parts[3:])
    store = _pending_broadcasts(context)
    _prune_pending_broadcasts(store)
    item = store.get(token)
    user = query.from_user
    if item is None or user is None or item["admin_id"] != user.id:
        if query.message:
            await query.edit_message_text(strings.BROADCAST_EXPIRED)
        return
    if choice == "lang":
        current = item.get("target", "").removeprefix("lang:")
        if query.message:
            await query.edit_message_text(
                "Choose the target language:",
                reply_markup=_kb_target_langs(token, current),
            )
        return
    if choice == "back":
        await _edit_preview(query, item, token)
        return
    if choice == "all":
        target = "all"
    elif choice == "act":
        target = "active:7"
    elif choice.startswith("l:"):
        code = choice.split(":", 1)[1]
        if code not in strings.AKI_LANG_CODE:
            return
        target = f"lang:{code}"
    else:
        return
    item["target"] = target
    item["total"] = await db(context).count_audience(target)
    await _edit_preview(query, item, token)


async def _handle_broadcast_callback(query, context: ContextTypes.DEFAULT_TYPE, data: str) -> None:
    action, token = data.rsplit(":", 1)
    store = _pending_broadcasts(context)
    _prune_pending_broadcasts(store)
    item = store.pop(token, None)
    user = query.from_user
    if item is None or user is None or item["admin_id"] != user.id:
        if query.message:
            await query.edit_message_text(strings.BROADCAST_EXPIRED)
        return
    if action == "adm:bcc":
        if query.message:
            await query.edit_message_text(strings.BROADCAST_CANCELLED)
        return
    if item["kind"] == "maintenance":
        await db(context).announce_maintenance(item.get("target", "all"))
    if query.message:
        await query.edit_message_text(strings.BROADCAST_SENDING.format(total=item["total"]))
    schedule_broadcast(
        context.application,
        context.bot,
        admin_id=item["admin_id"],
        message=item["message"],
        kind=item["kind"],
        parse_mode=item.get("parse_mode"),
        target=item.get("target", "all"),
    )
    logger.info(
        "Scheduled %s from admin %s to %s users (target=%s)",
        item["kind"],
        item["admin_id"],
        item["total"],
        item.get("target", "all"),
    )


def _parse_schedule_time(raw: str) -> datetime | None:
    text = raw.strip()
    match = _SCHEDULE_RELATIVE.match(text)
    if match:
        amount = int(match.group(1))
        unit = {"m": "minutes", "h": "hours", "d": "days"}[match.group(2).lower()]
        # Ten years is beyond any real plan and far below datetime's overflow.
        if not 0 < amount <= 5_256_000 or timedelta(**{unit: amount}).days > 3650:
            return None
        return datetime.now(UTC).replace(microsecond=0) + timedelta(**{unit: amount})
    match = _SCHEDULE_ABSOLUTE.match(text)
    if match:
        try:
            return datetime(
                int(match.group(1)),
                int(match.group(2)),
                int(match.group(3)),
                int(match.group(4)),
                int(match.group(5)),
                tzinfo=UTC,
            )
        except ValueError:
            return None
    return None


async def receive_schedule_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    data: dict[str, Any],
    raw_text: str,
) -> None:
    if not update.message or not update.effective_user:
        return
    if not _is_admin(update, context):
        return
    token = str(data.get("token") or "")
    store = _pending_broadcasts(context)
    _prune_pending_broadcasts(store)
    item = store.get(token)
    if item is None or item["admin_id"] != update.effective_user.id:
        await update.message.reply_text(strings.BROADCAST_EXPIRED)
        return
    when = _parse_schedule_time(raw_text)
    if when is None:
        await update.message.reply_text(strings.SCHEDULE_INVALID)
        set_pending(
            context,
            update.effective_user.id,
            kind="schedule_time",
            chat_id=update.effective_user.id,
            ttl=PENDING_BROADCAST_TTL_SECONDS,
            data={"token": token},
        )
        return
    if when <= datetime.now(UTC):
        await update.message.reply_text(strings.SCHEDULE_PAST)
        set_pending(
            context,
            update.effective_user.id,
            kind="schedule_time",
            chat_id=update.effective_user.id,
            ttl=PENDING_BROADCAST_TTL_SECONDS,
            data={"token": token},
        )
        return
    schedule_id = await db(context).add_scheduled_broadcast(
        item["admin_id"],
        item["kind"],
        item["message"],
        item.get("parse_mode"),
        item.get("target", "all"),
        when.replace(microsecond=0).isoformat(),
    )
    store.pop(token, None)
    await update.message.reply_text(
        strings.SCHEDULE_DONE.format(
            schedule_id=schedule_id,
            when=when.strftime("%Y-%m-%d %H:%M"),
            target=_target_label(item.get("target", "all")),
            total=item["total"],
        )
    )


async def _scheduled(query, context: ContextTypes.DEFAULT_TYPE, page: int) -> None:
    rows = await db(context).list_scheduled_broadcasts(
        limit=SCHEDULE_PAGE + 1, offset=page * SCHEDULE_PAGE, status="pending"
    )
    has_more = len(rows) > SCHEDULE_PAGE
    rows = rows[:SCHEDULE_PAGE]
    lines = ["🕒 <b>Scheduled announcements</b>\n\n"]
    buttons: list[list[InlineKeyboardButton]] = []
    for row in rows:
        when = str(row["run_at"])[:16].replace("T", " ")
        lines.append(
            f"<b>#{row['id']}</b> <code>{html.escape(when)} UTC</code> · "
            f"{html.escape(_target_label(row.get('target', 'all')))}\n"
            f"{html.escape(_truncate(str(row['message']), 180))}\n\n"
        )
        buttons.append(
            [InlineKeyboardButton(f"Cancel #{row['id']}", callback_data=f"adm:scancel:{row['id']}")]
        )
    if not rows:
        lines.append("<i>No pending scheduled announcements.</i>")
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton("Prev", callback_data=f"adm:sched:{page - 1}"))
    if has_more:
        nav.append(InlineKeyboardButton("Next", callback_data=f"adm:sched:{page + 1}"))
    if nav:
        buttons.append(nav)
    buttons.append([InlineKeyboardButton("‹ Admin", callback_data="adm:menu")])
    if query.message:
        await query.edit_message_text(
            "".join(lines),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(buttons),
        )


async def _broadcast_history(query, context: ContextTypes.DEFAULT_TYPE, page: int) -> None:
    rows = await db(context).list_broadcasts(
        limit=BROADCAST_HISTORY_PAGE + 1, offset=page * BROADCAST_HISTORY_PAGE
    )
    has_more = len(rows) > BROADCAST_HISTORY_PAGE
    rows = rows[:BROADCAST_HISTORY_PAGE]
    lines = ["📜 <b>Broadcast history</b>\n\n"]
    for row in rows:
        when = str(row["ts"])[:16].replace("T", " ")
        lines.append(
            f"<b>#{row['id']}</b> <code>{html.escape(when)}</code> "
            f"· {html.escape(str(row['kind']))} · "
            f"{html.escape(_target_label(row.get('target', 'all')))}\n"
            f"<code>{row['sent']}/{row['total']}</code> sent · "
            f"<code>{row['blocked']}</code> blocked · "
            f"<code>{row['failed']}</code> failed · "
            f"{html.escape(str(row['status']))}\n"
            f"{html.escape(_truncate(str(row['message']), 120))}\n\n"
        )
    if not rows:
        lines.append("<i>No broadcasts yet.</i>")
    buttons: list[list[InlineKeyboardButton]] = []
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton("Prev", callback_data=f"adm:bhist:{page - 1}"))
    if has_more:
        nav.append(InlineKeyboardButton("Next", callback_data=f"adm:bhist:{page + 1}"))
    if nav:
        buttons.append(nav)
    buttons.append([InlineKeyboardButton("‹ Admin", callback_data="adm:menu")])
    if query.message:
        await query.edit_message_text(
            "".join(lines),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(buttons),
        )


async def _handle_wrapped_callback(query, context: ContextTypes.DEFAULT_TYPE, data: str) -> None:
    action, token = data.rsplit(":", 1)
    store = context.application.bot_data.setdefault("pending_wrapped", {})
    now = time.monotonic()
    for key, value in list(store.items()):
        if now - value["ts"] > PENDING_BROADCAST_TTL_SECONDS:
            store.pop(key, None)
    item = store.pop(token, None)
    user = query.from_user
    if item is None or user is None or item["admin_id"] != user.id:
        if query.message:
            await query.edit_message_text(strings.BROADCAST_EXPIRED)
        return
    if action == "adm:wrapno":
        if query.message:
            await query.edit_message_text("Wrapped broadcast cancelled.")
        return
    if query.message:
        await query.edit_message_text(
            f"Generating and sending {item['year']} Wrapped to {item['count']} users..."
        )
    schedule_wrapped_broadcast(
        context.application,
        context.bot,
        admin_id=item["admin_id"],
        year=item["year"],
    )
    logger.info(
        "Scheduled Wrapped %s for %s users by admin %s",
        item["year"],
        item["count"],
        item["admin_id"],
    )


async def receive_wrapped_year(
    update: Update, context: ContextTypes.DEFAULT_TYPE, raw_text: str
) -> None:
    if not update.message or not update.effective_user:
        return
    if not _is_admin(update, context):
        return
    text = raw_text.strip()
    try:
        year = int(text)
    except ValueError:
        await update.message.reply_text("Send a numeric year, e.g. 2026.")
        return
    if not 2000 <= year <= 2100:
        await update.message.reply_text("Year must be between 2000 and 2100.")
        return
    database = db(context)
    start_day, end_day, _, _ = year_bounds(year)
    user_ids = await database.wrapped_eligible_users(start_day, end_day)
    if not user_ids:
        await update.message.reply_text(f"No users have activity for {year} Wrapped.")
        return
    admin_user = await database.get_user(update.effective_user.id)
    preview = (
        await build_wrapped_message(database, admin_user, year) if admin_user is not None else None
    )
    header = f"Preview ({len(user_ids)} users) for {year} Wrapped:"
    if preview:
        body = f"{header}\n\n{preview}"
    else:
        body = f"{header}\n\n<i>You have no activity for {year}; preview unavailable.</i>"
    token = secrets.token_hex(4)
    store = context.application.bot_data.setdefault("pending_wrapped", {})
    store[token] = {
        "admin_id": update.effective_user.id,
        "year": year,
        "count": len(user_ids),
        "ts": time.monotonic(),
    }
    try:
        await update.message.reply_text(
            body,
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            f"Send to {len(user_ids)} users",
                            callback_data=f"adm:wrapok:{token}",
                        ),
                        InlineKeyboardButton("Cancel", callback_data=f"adm:wrapno:{token}"),
                    ]
                ]
            ),
        )
    except BadRequest as exc:
        store.pop(token, None)
        logger.warning("Wrapped preview failed: %s", exc.message)
        await update.message.reply_text(f"Formatting error: {exc.message}\nTry again.")


async def cmd_wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    if not _is_admin(update, context):
        await update.message.reply_text("Unknown command. Try /help")
        return
    payload = _command_payload(update)
    if not payload:
        await _prompt_admin_input(
            context,
            update.effective_user.id,
            "wrapped_year",
            strings.WRAPPED_YEAR_PROMPT,
        )
        return
    await receive_wrapped_year(update, context, payload)


async def receive_report_reply(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    data: dict[str, Any],
    raw_text: str,
) -> None:
    if not update.message or not update.effective_user:
        return
    if not _is_admin(update, context):
        return
    reply = raw_text.strip()
    if not reply:
        await update.message.reply_text("Reply is empty.")
        return
    if len(reply) > 2000:
        await update.message.reply_text("Reply is too long. Keep it under 2000 characters.")
        return
    try:
        report_id = int(data.get("report_id"))
    except (TypeError, ValueError):
        await update.message.reply_text("Report not found.")
        return
    row = await db(context).reply_report(report_id, reply)
    if row is None:
        await update.message.reply_text("Report not found or already resolved.")
        return
    user_id = row.get("user_id")
    delivered = False
    if user_id is not None:
        try:
            await context.bot.send_message(
                chat_id=int(user_id),
                text=(
                    f"📩 <b>Admin replied to your report #{report_id}</b>\n\n{html.escape(reply)}"
                ),
                parse_mode=ParseMode.HTML,
            )
            delivered = True
        except Exception as exc:
            logger.warning(
                "Could not deliver reply for report #%s: %s", report_id, type(exc).__name__
            )
    if delivered:
        await update.message.reply_text(f"Reply sent for report #{report_id} and report resolved.")
    else:
        await update.message.reply_text(
            f"Report #{report_id} is resolved, but the reply was not delivered. "
            "The user may have blocked the bot."
        )


def _user_detail_text(user) -> str:
    return (
        "👤 <b>User details</b>\n\n"
        f"<b>Name</b>: {html.escape(user.first_name or '-')}\n"
        f"<b>Username</b>: <code>{html.escape(user.username or '-')}</code>\n"
        f"<b>ID</b>: <code>{user.user_id}</code>\n"
        f"<b>Status</b>: {'🚫 banned' if user.is_banned else '✅ active'}\n"
        f"<b>Language</b>: <code>{html.escape(user.aki_lang)}</code>\n"
        f"<b>Theme</b>: <code>{html.escape(user.aki_theme)}</code>\n"
        f"<b>Child mode</b>: <code>{'on' if user.child_mode else 'off'}</code>\n\n"
        f"<b>Games</b>: <code>{user.total_guess}</code> · "
        f"<b>Correct</b>: <code>{user.correct_guess}</code> · "
        f"<b>Wrong</b>: <code>{user.wrong_guess}</code>\n"
        f"<b>Streak</b>: <code>{user.current_streak}</code> "
        f"(best <code>{user.longest_streak}</code>)\n"
        f"<b>Last seen</b>: <code>{html.escape(user.last_seen_at[:16])}</code>"
    )


def _kb_user(user, admin_ids: frozenset[int]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if user.user_id not in admin_ids:
        if user.is_banned:
            rows.append(
                [InlineKeyboardButton("✅ Unban", callback_data=f"adm:unban:{user.user_id}")]
            )
        else:
            rows.append([InlineKeyboardButton("🚫 Ban", callback_data=f"adm:ban:{user.user_id}")])
    rows.append([InlineKeyboardButton("‹ Users", callback_data="adm:users:0")])
    return InlineKeyboardMarkup(rows)


async def receive_find_user_text(
    update: Update, context: ContextTypes.DEFAULT_TYPE, raw_text: str
) -> None:
    if not update.message or not update.effective_user:
        return
    if not _is_admin(update, context):
        return
    try:
        user_id = int(raw_text.strip())
    except ValueError:
        await update.message.reply_text("Send a numeric Telegram user ID.")
        return
    user = await db(context).get_user(user_id)
    if user is None:
        await update.message.reply_text("User not found.")
        return
    await update.message.reply_text(
        _user_detail_text(user),
        parse_mode=ParseMode.HTML,
        reply_markup=_kb_user(user, settings(context).admin_ids),
    )


async def _set_banned_callback(query, context, target_id: int, banned: bool) -> None:
    if target_id in settings(context).admin_ids:
        if query.message:
            await query.message.edit_text(
                "Cannot restrict an admin account.",
                reply_markup=_kb_back(),
            )
        return
    await db(context).set_banned(target_id, banned)
    user = await db(context).get_user(target_id)
    if query.message:
        if user is None:
            await query.message.edit_text("User not found.", reply_markup=_kb_back())
            return
        await query.message.edit_text(
            _user_detail_text(user),
            parse_mode=ParseMode.HTML,
            reply_markup=_kb_user(user, settings(context).admin_ids),
        )


def _date_bounds(period: str, now: datetime | None = None) -> tuple[str | None, str | None]:
    if period == "all":
        return None, None
    current = now or datetime.now(UTC)
    today = current.date()
    if period == "day":
        start = today
        end = today + timedelta(days=1)
    elif period == "week":
        start = today - timedelta(days=today.weekday())
        end = start + timedelta(days=7)
    else:
        start = today.replace(day=1)
        if today.month == 12:
            end = date(today.year + 1, 1, 1)
        else:
            end = date(today.year, today.month + 1, 1)
    return start.isoformat(), end.isoformat()


def _fmt_latency(value: float) -> str:
    if value >= 1000:
        return f"{value / 1000:.2f}s"
    return f"{value:.0f}ms"


async def _api_stats(query, context: ContextTypes.DEFAULT_TYPE, period: str) -> None:
    database = db(context)
    labels = {"day": "Today", "week": "This week", "month": "This month", "all": "All time"}
    start, end = _date_bounds(period)
    summary = await database.api_summary(start, end)
    kinds = await database.api_breakdown(start, end)
    errors = await database.api_errors(start, end)
    series = await database.api_daily_series(7)
    lines = [
        "📈 <b>API statistics</b>\n",
        f"<i>{labels[period]} · UTC</i>\n\n",
        "<b>Summary</b>\n",
        f"• Total calls: <code>{summary['total']}</code>\n",
        f"• Passed: <code>{summary['ok']}</code> · Failed: <code>{summary['failed']}</code>\n",
        f"• Success rate: <code>{summary['success_rate']:.1f}%</code>\n",
        f"• Avg latency: <code>{_fmt_latency(summary['avg_latency_ms'])}</code>\n\n",
        "<b>By operation</b>\n",
    ]
    if kinds:
        for row in kinds:
            lines.append(
                f"• <code>{html.escape(str(row['kind']))}</code>: "
                f"<code>{row['total']}</code> calls "
                f"(<code>{row['ok']}</code> ok / <code>{row['failed']}</code> fail) · "
                f"{row['success_rate']:.1f}% · {_fmt_latency(row['avg_latency_ms'])}\n"
            )
    else:
        lines.append("<i>No API calls recorded in this period.</i>\n")
    lines.append("\n<b>Top errors</b>\n")
    if errors:
        for row in errors:
            lines.append(
                f"• <code>{html.escape(str(row['error_type']))}</code>: "
                f"<code>{row['calls']}</code>\n"
            )
    else:
        lines.append("<i>none</i>\n")
    if series:
        lines.append("\n<b>Last 7 days</b>\n")
        for row in series:
            lines.append(
                f"<code>{html.escape(str(row['day']))}</code> · "
                f"<code>{row['total']}</code> calls · "
                f"✅ <code>{row['ok']}</code> · ❌ <code>{row['failed']}</code> · "
                f"{_fmt_latency(row['avg_latency_ms'])}\n"
            )
    buttons = []
    period_row = []
    for code in ("day", "week", "month", "all"):
        label = labels[code]
        if code == period:
            label = f"[{label}]"
        period_row.append(InlineKeyboardButton(label, callback_data=f"adm:api:{code}"))
    buttons.append(period_row)
    buttons.append(
        [
            InlineKeyboardButton("🔄 Refresh", callback_data=f"adm:api:{period}"),
            InlineKeyboardButton("‹ Admin", callback_data="adm:menu"),
        ]
    )
    if query.message:
        await query.edit_message_text(
            "".join(lines),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(buttons),
        )


async def _overview(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    database = db(context)
    cfg = settings(context)
    users = await database.total_users()
    games_total = await database.total_games()
    open_reports = await database.count_open_reports()
    pending_schedule = await database.count_pending_scheduled()
    active = sessions(context).active_count
    now = datetime.now(UTC)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    week_start = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    week_end = week_start + timedelta(days=7)
    day = await database.period_stats(day_start.isoformat(), day_end.isoformat())
    week = await database.period_stats(week_start.isoformat(), week_end.isoformat())
    new_today = await database.count_users_since(day_start.isoformat())
    top_streak_rows = await database.leaderboard("current_streak", limit=1)
    top_streak = top_streak_rows[0] if top_streak_rows else None
    latest = await database.latest_broadcast()
    maintenance_state = await database.get_state("maintenance_announced")
    backup_at = await database.get_state("backup_last_at")
    backup_status = await database.get_state("backup_last_status")
    game_service = context.application.bot_data.get("games")
    uptime_start = getattr(game_service, "started_at", None)
    if isinstance(uptime_start, datetime):
        delta = now - uptime_start
        hours, rem = divmod(int(delta.total_seconds()), 3600)
        minutes = rem // 60
        uptime = f"{hours}h {minutes}m"
    else:
        uptime = "?"
    last_success = getattr(game_service, "last_success_at", None)
    last_error = getattr(game_service, "last_error_at", None)
    last_error_type = getattr(game_service, "last_error_type", None)
    error_count = getattr(game_service, "error_count", 0)
    success_count = getattr(game_service, "success_count", 0)
    api_day = await database.api_summary(*_date_bounds("day", now))
    api_week = await database.api_summary(*_date_bounds("week", now))
    api_month = await database.api_summary(*_date_bounds("month", now))
    api_all = await database.api_summary(None, None)
    backup_line = "disabled"
    if cfg.backup_enabled:
        if backup_at:
            backup_line = f"{backup_status or 'ok'} · {str(backup_at)[:16].replace('T', ' ')}"
        else:
            backup_line = "pending first run"
    broadcast_line = "none"
    if latest:
        broadcast_line = f"#{latest['id']} {latest['sent']}/{latest['total']} · {latest['status']}"
    streak_line = "—"
    if top_streak is not None:
        streak_line = (
            f"<b>{html.escape(top_streak.display_name)}</b> · "
            f"<code>{int(top_streak.value)}</code> days"
        )
    text = (
        f"📊 <b>Bot status</b>\n"
        f"<i>{now.strftime('%Y-%m-%d %H:%M')} UTC</i>\n\n"
        f"<b>⚙️ Service</b>\n"
        f"• State: <b>🟢 Online</b>\n"
        f"• Version: <code>{__version__}</code>\n"
        f"• Uptime: <code>{uptime}</code>\n"
        f"• Solver: <code>{html.escape(cfg.solver_url or 'none')}</code>\n"
        f"• Maintenance: <code>{'pending restart' if maintenance_state == '1' else 'off'}</code>\n"
        f"• Last success: <code>{html.escape(str(last_success or 'never')[:19])}</code>\n"
        f"• Last error: <code>{html.escape(str(last_error or 'none'))}</code>"
        f"{f' ({html.escape(str(last_error_type))})' if last_error_type else ''}\n"
        f"• Calls: <code>{success_count}</code> ok · <code>{error_count}</code> failed\n\n"
        f"<b>👥 Community</b>\n"
        f"• Users: <code>{users}</code> (+<code>{new_today}</code> today)\n"
        f"• Top streak: {streak_line}\n"
        f"• Live sessions: <code>{active}</code>\n\n"
        f"<b>🎮 Gameplay</b>\n"
        f"• Total games: <code>{games_total}</code>\n"
        f"• Today: <code>{day['starts']}</code> played · "
        f"<code>{day['wins']}</code> wins · <code>{day['losses']}</code> losses\n"
        f"• This week: <code>{week['starts']}</code> played · "
        f"<code>{week['wins']}</code> wins · <code>{week['losses']}</code> losses\n\n"
        f"<b>📡 API calls</b>\n"
        f"• Today: <code>{api_day['total']}</code> "
        f"(<code>{api_day['ok']}</code> ok / <code>{api_day['failed']}</code> fail)\n"
        f"• Week: <code>{api_week['total']}</code> "
        f"(<code>{api_week['ok']}</code> ok / <code>{api_week['failed']}</code> fail)\n"
        f"• Month: <code>{api_month['total']}</code> "
        f"(<code>{api_month['ok']}</code> ok / <code>{api_month['failed']}</code> fail)\n"
        f"• All time: <code>{api_all['total']}</code> · "
        f"{api_all['success_rate']:.1f}% ok\n\n"
        f"<b>📬 Admin queue</b>\n"
        f"• Open reports: <code>{open_reports}</code>\n"
        f"• Scheduled: <code>{pending_schedule}</code>\n"
        f"• Last broadcast: <code>{html.escape(broadcast_line)}</code>\n"
        f"• Backup: <code>{html.escape(backup_line)}</code>"
    )
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🔄 Refresh", callback_data="adm:ov"),
                InlineKeyboardButton("👥 Users", callback_data="adm:users:0"),
            ],
            [
                InlineKeyboardButton("📬 Reports", callback_data="adm:reports:0"),
                InlineKeyboardButton("📣 Broadcast", callback_data="adm:bcast"),
            ],
            [InlineKeyboardButton("‹ Admin", callback_data="adm:menu")],
        ]
    )
    if query.message:
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)


async def _reports(query, context: ContextTypes.DEFAULT_TYPE, page: int) -> None:
    rows = await db(context).list_reports(
        limit=REPORT_PAGE + 1, offset=page * REPORT_PAGE, status="open"
    )
    has_more = len(rows) > REPORT_PAGE
    rows = rows[:REPORT_PAGE]
    lines = ["📬 <b>Open reports</b>\n\n"]
    report_buttons: list[list[InlineKeyboardButton]] = []
    for r in rows:
        name = r.get("username") or r.get("first_name") or ""
        lines.append(
            f"<b>#{r['id']}</b> <code>{html.escape(str(r['ts'])[:16])}</code> "
            f"user <code>{r['user_id']}</code> {html.escape(str(name))}\n"
            f"{html.escape(_truncate(str(r['message']), 400))}\n"
        )
        if r.get("category") and r["category"] != "user":
            lines.append(f"<i>Category:</i> <code>{html.escape(str(r['category']))}</code>\n")
        if r.get("context"):
            lines.append(
                f"<i>Context:</i> <code>{html.escape(_truncate(str(r['context']), 200))}</code>\n"
            )
        lines.append("\n")
        report_buttons.append(
            [
                InlineKeyboardButton(f"💬 Reply #{r['id']}", callback_data=f"adm:rpl:{r['id']}"),
                InlineKeyboardButton(f"✅ Resolve #{r['id']}", callback_data=f"adm:rslv:{r['id']}"),
            ]
        )
    if not rows:
        lines.append("<i>No open reports.</i>")
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton("Prev", callback_data=f"adm:reports:{page - 1}"))
    if has_more:
        nav.append(InlineKeyboardButton("Next", callback_data=f"adm:reports:{page + 1}"))
    if nav:
        report_buttons.append(nav)
    report_buttons.append([InlineKeyboardButton("‹ Admin", callback_data="adm:menu")])
    if query.message:
        await query.edit_message_text(
            "".join(lines),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(report_buttons),
        )


async def _users(query, context: ContextTypes.DEFAULT_TYPE, page: int) -> None:
    rows = await db(context).list_users(offset=page * PAGE, limit=PAGE + 1)
    has_more = len(rows) > PAGE
    rows = rows[:PAGE]
    lines = ["👥 <b>Recent users</b>\n\n"]
    for u in rows:
        name = html.escape(u.display_name)
        flag = " 🚫" if u.is_banned else ""
        lines.append(
            f"- <code>{u.user_id}</code> {name}{flag} - "
            f"{u.correct_guess}W/{u.total_guess}G · 🔥{u.current_streak}\n"
        )
    if not rows:
        lines.append("<i>empty</i>")
    rows_kb: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton("🔍 Find user", callback_data="adm:find")]
    ]
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton("Prev", callback_data=f"adm:users:{page - 1}"))
    if has_more:
        nav.append(InlineKeyboardButton("Next", callback_data=f"adm:users:{page + 1}"))
    if nav:
        rows_kb.append(nav)
    rows_kb.append([InlineKeyboardButton("‹ Admin", callback_data="adm:menu")])
    if query.message:
        await query.edit_message_text(
            "".join(lines),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(rows_kb),
        )


async def _events(query, context: ContextTypes.DEFAULT_TYPE, page: int) -> None:
    events = await db(context).recent_events(limit=20)
    lines = ["🧾 <b>Recent events</b>\n\n"]
    for e in events:
        uid = e.get("user_id") or "-"
        uname = e.get("username") or e.get("first_name") or ""
        lines.append(
            f"<code>{html.escape(str(e['ts'])[:16])}</code> "
            f"<b>{html.escape(e['event_type'])}</b> "
            f"{uid} {html.escape(str(uname))}\n"
        )
    if not events:
        lines.append("<i>none</i>")
    if query.message:
        await query.edit_message_text(
            "".join(lines),
            parse_mode=ParseMode.HTML,
            reply_markup=_kb_back(),
        )


async def receive_admin_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    kind: str,
    raw_text: str,
) -> None:
    if not update.message or not update.effective_user:
        return
    if not _is_admin(update, context):
        return
    text = raw_text.strip()
    if not text:
        await update.message.reply_text(strings.BROADCAST_EMPTY)
        return
    if len(text) > BROADCAST_MAX_LENGTH:
        await update.message.reply_text(
            strings.BROADCAST_TOO_LONG.format(limit=BROADCAST_MAX_LENGTH)
        )
        return
    target = "all"
    total = await db(context).count_audience(target)
    parse_mode = detect_parse_mode(text)
    store = _pending_broadcasts(context)
    _prune_pending_broadcasts(store)
    token = secrets.token_hex(4)
    item = {
        "admin_id": update.effective_user.id,
        "kind": kind,
        "message": text,
        "parse_mode": parse_mode,
        "target": target,
        "ts": time.monotonic(),
        "total": total,
    }
    store[token] = item
    try:
        await update.message.reply_text(
            _preview_text(item),
            parse_mode=parse_mode,
            reply_markup=_kb_broadcast(token, item),
        )
    except BadRequest as exc:
        store.pop(token, None)
        logger.warning("Broadcast preview failed: %s", exc.message)
        await update.message.reply_text(
            f"Formatting error: {exc.message}\nFix the message and try again."
        )


def _command_payload(update: Update) -> str:
    raw = update.message.text if update.message and update.message.text else ""
    parts = raw.split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    if not _is_admin(update, context):
        await update.message.reply_text("Unknown command. Try /help")
        return
    text = _command_payload(update)
    if not text:
        await _prompt_admin_input(
            context, update.effective_user.id, "broadcast", strings.BROADCAST_PROMPT
        )
        return
    await receive_admin_text(update, context, "broadcast", text)


async def cmd_maintenance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    if not _is_admin(update, context):
        await update.message.reply_text("Unknown command. Try /help")
        return
    text = _command_payload(update)
    if not text:
        await _prompt_admin_input(
            context, update.effective_user.id, "maintenance", strings.MAINTENANCE_PROMPT
        )
        return
    await receive_admin_text(update, context, "maintenance", text)


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Public-ish lightweight stats; live sessions only for admins."""
    if not update.message:
        return
    database = db(context)
    users = await database.total_users()
    games_n = await database.total_games()
    text = f"Users: <b>{users}</b> | Games: <b>{games_n}</b>"
    if _is_admin(update, context):
        text += f" | Live: <b>{sessions(context).active_count}</b>"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


def register(app: Application) -> None:
    app.add_handler(CommandHandler("admin", cmd_admin))
    app.add_handler(CommandHandler("broadcast", cmd_broadcast))
    app.add_handler(CommandHandler("maintenance", cmd_maintenance))
    app.add_handler(CommandHandler("wrapped", cmd_wrapped))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CallbackQueryHandler(admin_callback, pattern=r"^adm:"))
