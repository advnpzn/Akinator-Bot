"""UI copy and language labels."""

from __future__ import annotations

REPORT_ADMIN_NOTICE = (
    "<b>New report #{report_id}</b>\n"
    "From: {name} (<code>{user_id}</code>)\n\n"
    "{message}\n\n"
    "Open <code>/admin</code> → Reports to manage it."
)

BROADCAST_PROMPT = (
    "Send the message to broadcast. Line breaks and Telegram HTML tags such as "
    "<b>, <i>, <code> are supported.\nSend /admin to cancel."
)
MAINTENANCE_PROMPT = (
    "Send the offline/maintenance notice. Line breaks and HTML tags are supported.\n"
    "The bot will automatically announce when it is back online after its next start.\n"
    "Send /admin to cancel."
)
BROADCAST_TOO_LONG = "Message is too long. Keep it under {limit} characters."
BROADCAST_EMPTY = "Message is empty. Nothing was sent."
BROADCAST_PREVIEW = "Preview ({target} · {total} users):\n\n{message}\n\nSend this message?"
MAINTENANCE_PREVIEW = (
    "Maintenance notice preview ({target} · {total} users):\n\n{message}\n\n"
    "Send it now and automatically announce when the bot is back online?"
)
BROADCAST_SENDING = "Sending to {total} users..."
BROADCAST_CANCELLED = "Broadcast cancelled."
BROADCAST_EXPIRED = "This broadcast preview expired. Start again from /admin."
BACK_ONLINE_MSG = "Akinator bot is back online. Use /play to start a new game."
SCHEDULE_PROMPT = (
    "When should this announcement be sent (UTC)?\n"
    "Send 30m, 2h, 1d, or YYYY-MM-DD HH:MM.\nSend /admin to cancel."
)
SCHEDULE_INVALID = "Invalid schedule time. Use 30m, 2h, 1d, or YYYY-MM-DD HH:MM UTC."
SCHEDULE_PAST = "That time is in the past. Send a future time in UTC."
SCHEDULE_DONE = (
    "Scheduled broadcast #{schedule_id} for {when} UTC\nTarget: {target} · {total} users"
)
WRAPPED_YEAR_PROMPT = (
    "Send the year for the personalized Wrapped broadcast (e.g. 2026).\nSend /admin to cancel."
)

INLINE_TITLE = "Play Akinator"
INLINE_DESC = "Guess the character - works in this chat"
INLINE_START_TEXT = (
    "<b>Akinator</b>\n\n"
    "Think of a character. Tap <b>Start game</b> when ready.\n"
    "<i>Only {owner} can play this round.</i>"
)

AKI_LANG_CODE: dict[str, str] = {
    "en": "English",
    "ar": "Arabic",
    "cn": "Chinese",
    "de": "German",
    "es": "Spanish",
    "fr": "French",
    "il": "Hebrew",
    "it": "Italian",
    "jp": "Japanese",
    "kr": "Korean",
    "nl": "Dutch",
    "pl": "Polish",
    "pt": "Portuguese",
    "ru": "Russian",
    "tr": "Turkish",
    "id": "Indonesian",
}
