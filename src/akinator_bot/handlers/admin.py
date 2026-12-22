"""Admin panel - overview, users, events, reports, broadcasts."""

from __future__ import annotations

import html
import logging
import secrets
import time
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from akinator_bot import strings
from akinator_bot.broadcast import detect_parse_mode, schedule_broadcast
from akinator_bot.handlers.common import db, sessions, settings
from akinator_bot.handlers.pending import set_pending

logger = logging.getLogger(__name__)

PAGE = 10
REPORT_PAGE = 4
BROADCAST_MAX_LENGTH = 3500
PENDING_BROADCAST_TTL_SECONDS = 600


def _is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    if not user:
        return False
    chat = update.effective_chat
    return bool(chat and chat.type == "private" and user.id in settings(context).admin_ids)


def _kb_main(open_reports: int = 0) -> InlineKeyboardMarkup:
    reports_label = f"Reports ({open_reports})" if open_reports else "Reports"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Overview", callback_data="adm:ov"),
                InlineKeyboardButton("Users", callback_data="adm:users:0"),
            ],
            [
                InlineKeyboardButton("Events", callback_data="adm:ev:0"),
                InlineKeyboardButton("Sessions", callback_data="adm:sess"),
            ],
            [
                InlineKeyboardButton(reports_label, callback_data="adm:reports:0"),
                InlineKeyboardButton("Broadcast", callback_data="adm:bcast"),
            ],
            [
                InlineKeyboardButton("Maintenance notice", callback_data="adm:maint"),
            ],
            [InlineKeyboardButton("Close", callback_data="adm:close")],
        ]
    )


def _kb_back() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("< Admin", callback_data="adm:menu")]])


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
) -> None:
    set_pending(
        context,
        user_id,
        kind=kind,
        chat_id=user_id,
        ttl=PENDING_BROADCAST_TTL_SECONDS,
    )
    await context.bot.send_message(chat_id=user_id, text=prompt)


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    if not _is_admin(update, context):
        await update.message.reply_text("Unknown command. Try /help")
        return

    open_reports = await db(context).count_open_reports()
    await update.message.reply_text(
        "<b>Admin panel</b>",
        parse_mode=ParseMode.HTML,
        reply_markup=_kb_main(open_reports),
    )


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    if not _is_admin(update, context):
        await query.answer("Nope.", show_alert=True)
        return
    await query.answer()

    data = query.data
    if data == "adm:close":
        if query.message:
            await query.message.delete()
        return
    if data == "adm:menu":
        if query.message:
            open_reports = await db(context).count_open_reports()
            await query.edit_message_text(
                "<b>Admin panel</b>",
                parse_mode=ParseMode.HTML,
                reply_markup=_kb_main(open_reports),
            )
        return
    if data == "adm:ov":
        await _overview(query, context)
        return
    if data == "adm:sess":
        n = sessions(context).active_count
        if query.message:
            await query.edit_message_text(
                f"<b>Active game sessions:</b> <code>{n}</code>",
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
    if data == "adm:bcast":
        await _prompt_admin_input(
            context,
            update.effective_user.id if update.effective_user else 0,
            "broadcast",
            strings.BROADCAST_PROMPT,
        )
        return
    if data == "adm:maint":
        await _prompt_admin_input(
            context,
            update.effective_user.id if update.effective_user else 0,
            "maintenance",
            strings.MAINTENANCE_PROMPT,
        )
        return
    if data.startswith("adm:bcs:") or data.startswith("adm:bcc:"):
        await _handle_broadcast_callback(query, context, data)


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
    if query.message:
        await query.edit_message_text(strings.BROADCAST_SENDING.format(total=item["total"]))
    if item["kind"] == "maintenance":
        await db(context).set_state("maintenance_announced", "1")
    schedule_broadcast(
        context.application,
        context.bot,
        admin_id=item["admin_id"],
        message=item["message"],
        kind=item["kind"],
        parse_mode=item.get("parse_mode"),
    )
    logger.info(
        "Scheduled %s from admin %s to %s users",
        item["kind"],
        item["admin_id"],
        item["total"],
    )


async def _reports(query, context: ContextTypes.DEFAULT_TYPE, page: int) -> None:
    rows = await db(context).list_reports(
        limit=REPORT_PAGE + 1, offset=page * REPORT_PAGE, status="open"
    )
    has_more = len(rows) > REPORT_PAGE
    rows = rows[:REPORT_PAGE]
    lines = ["<b>Open reports</b>\n\n"]
    report_buttons: list[list[InlineKeyboardButton]] = []
    for r in rows:
        name = r.get("username") or r.get("first_name") or ""
        lines.append(
            f"<b>#{r['id']}</b> <code>{html.escape(str(r['ts']))}</code> "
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
                InlineKeyboardButton(
                    f"Resolve #{r['id']}",
                    callback_data=f"adm:rslv:{r['id']}",
                )
            ]
        )
    if not rows:
        lines.append("<i>none</i>")
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton("Prev", callback_data=f"adm:reports:{page - 1}"))
    if has_more:
        nav.append(InlineKeyboardButton("Next", callback_data=f"adm:reports:{page + 1}"))
    if nav:
        report_buttons.append(nav)
    report_buttons.append([InlineKeyboardButton("< Admin", callback_data="adm:menu")])
    if query.message:
        await query.edit_message_text(
            "".join(lines),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(report_buttons),
        )


async def _overview(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    database = db(context)
    users = await database.total_users()
    games = await database.total_games()
    open_reports = await database.count_open_reports()
    active = sessions(context).active_count
    cfg = settings(context)
    text = (
        "<b>Overview</b>\n\n"
        f"Users: <code>{users}</code>\n"
        f"Games started: <code>{games}</code>\n"
        f"Live sessions: <code>{active}</code>\n"
        f"Open reports: <code>{open_reports}</code>\n"
        f"Solver: <code>{html.escape(cfg.solver_url or 'none')}</code>\n"
        f"DB: <code>{html.escape(str(cfg.database_path))}</code>"
    )
    if query.message:
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=_kb_back())


async def _users(query, context: ContextTypes.DEFAULT_TYPE, page: int) -> None:
    rows = await db(context).list_users(offset=page * PAGE, limit=PAGE + 1)
    has_more = len(rows) > PAGE
    rows = rows[:PAGE]
    lines = ["<b>Recent users</b>\n"]
    for u in rows:
        name = html.escape(u.display_name)
        lines.append(f"- <code>{u.user_id}</code> {name} - {u.correct_guess}W/{u.total_guess}G\n")
    if not rows:
        lines.append("<i>empty</i>")
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton("Prev", callback_data=f"adm:users:{page - 1}"))
    if has_more:
        nav.append(InlineKeyboardButton("Next", callback_data=f"adm:users:{page + 1}"))
    rows_kb = [nav] if nav else []
    rows_kb.append([InlineKeyboardButton("< Admin", callback_data="adm:menu")])
    if query.message:
        await query.edit_message_text(
            "".join(lines),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(rows_kb),
        )


async def _events(query, context: ContextTypes.DEFAULT_TYPE, page: int) -> None:
    events = await db(context).recent_events(limit=20)
    lines = ["<b>Recent events</b>\n"]
    for e in events:
        uid = e.get("user_id") or "-"
        uname = e.get("username") or e.get("first_name") or ""
        lines.append(
            f"<code>{html.escape(str(e['ts']))}</code> "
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
    total = await db(context).total_users()
    parse_mode = detect_parse_mode(text)
    store = _pending_broadcasts(context)
    _prune_pending_broadcasts(store)
    token = secrets.token_hex(4)
    store[token] = {
        "admin_id": update.effective_user.id,
        "kind": kind,
        "message": text,
        "parse_mode": parse_mode,
        "ts": time.monotonic(),
        "total": total,
    }
    template = strings.MAINTENANCE_PREVIEW if kind == "maintenance" else strings.BROADCAST_PREVIEW
    preview = template.format(total=total, message=text)
    try:
        await update.message.reply_text(
            preview,
            parse_mode=parse_mode,
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("Send to all", callback_data=f"adm:bcs:{token}"),
                        InlineKeyboardButton("Cancel", callback_data=f"adm:bcc:{token}"),
                    ]
                ]
            ),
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
            context,
            update.effective_user.id,
            "broadcast",
            strings.BROADCAST_PROMPT,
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
            context,
            update.effective_user.id,
            "maintenance",
            strings.MAINTENANCE_PROMPT,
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
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CallbackQueryHandler(admin_callback, pattern=r"^adm:"))
