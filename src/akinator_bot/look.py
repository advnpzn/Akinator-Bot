"""Optional button colours (BUTTON_COLORS=true) and premium emoji (EMOJI=true).

Handlers, keyboards and catalogs know nothing about either. This bot dresses every
message on the way out, and each premium emoji carries the normal one that Telegram
shows where it can't.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
from telegram.constants import KeyboardButtonStyle
from telegram.error import BadRequest
from telegram.ext import ExtBot

logger = logging.getLogger(__name__)

# https://t.me/addemoji/tgiosicons, except the flame (vector_icons_by_fStikBot).
_HISTORY = "5775896410780079073"
_GLOBE = "5776233299424843260"
_CALENDAR = "5890937706803894250"
_INBOX = "5776182936638329359"
_GEAR = "5904258298764334001"
_CHART = "5938539885907415367"
_EXIT = "6035130900075777681"
_CONTROLLER = "5938413566624272793"
_CHECK = "5774022692642492953"
_CROSS = "5774077015388852135"
_BACK = "5960671702059848143"

EMOJI: dict[str, str] = {
    "🎮": _CONTROLLER,
    "▶": "5773626993010546707",
    "📊": "5936143551854285132",
    "👤": "5904630315946611415",
    "👥": "6032609071373226027",
    "🕒": _HISTORY,
    "📜": _HISTORY,
    "🌍": _GLOBE,
    "🎭": "6032625495328165724",
    "✅": _CHECK,
    "❌": _CROSS,
    "❓": "6030848053177486888",
    "🎯": "6032949275732742941",
    "⚠": "6030563507299160824",
    "⌛": "5891211339170326418",
    "🔒": "6037249452824072506",
    "🔔": "6039486778597970865",
    "🚫": _EXIT,
    "📅": _CALENDAR,
    "🗓": _CALENDAR,
    "⚡": "5884428842780594914",
    "🎉": "6041731551845159060",
    "🎁": "6037175527846975726",
    "📣": "6021418126061605425",
    "📬": _INBOX,
    "📩": _INBOX,
    "💬": "6030512294109122096",
    "🔍": "6032850693348399258",
    "🧾": "5766994197705921104",
    "📈": _CHART,
    "📡": _CHART,
    "🔄": "6030657343744644592",
    "🛠": _GEAR,
    "⚙": _GEAR,
    "🏆": "5805553606635559688",
    "🔥": "5222148368955877900",
}

_GO = KeyboardButtonStyle.PRIMARY
_YES = KeyboardButtonStyle.SUCCESS
_NO = KeyboardButtonStyle.DANGER

# The look of a button, by what it does: its colour and its icon.
_ACTIONS = tuple(
    (re.compile(pattern), style, icon)
    for pattern, style, icon in (
        (r"menu:play|chp:\w+", _GO, _CONTROLLER),
        (r"menu:lead", None, EMOJI["📊"]),
        (r"menu:me", None, EMOJI["👤"]),
        (r"menu:history", None, _HISTORY),
        (r"menu:lang", None, _GLOBE),
        (r"menu:theme", None, EMOJI["🎭"]),
        (r"menu:child", None, "6030445631921721471"),
        (r"child:1", _YES, None),
        (r"a:\w+:\d+:0|w:\w+:\d+:y", _YES, _CHECK),
        (r"a:\w+:\d+:1|w:\w+:\d+:n", _NO, _CROSS),
        (r"a:\w+:\d+:2", None, EMOJI["❓"]),
        (r"a:\w+:\d+:3", None, "6041720006973067267"),
        (r"a:\w+:\d+:4", None, "6041716699848249286"),
        (r"a:\w+:\d+:b", None, _BACK),
        (r"x:\w+", None, _EXIT),
        (r"g:x:\w+", _NO, _EXIT),
        (r"g:c:\w+", _GO, EMOJI["▶"]),
        (r"report:new", None, "6041923781696426657"),
    )
)
_SHARE = "5963103826075456248"

_ANY = "|".join(map(re.escape, EMOJI))
# Skips tags, everything inside code and links, and joined sequences such as a
# heart on fire.
_GLYPH = re.compile(
    rf"<(code|pre|a)\b.*?</\1>|<[^>]+>|(?<!\u200d)(?P<glyph>{_ANY})\ufe0f?(?!\u200d)", re.DOTALL
)
_LEADING = re.compile(f"({_ANY}|‹)\ufe0f?\\s*(?=\\S)")


def premium_html(text: str) -> str:
    if "<tg-emoji" in text:  # An admin's own premium emoji.
        return text
    return _GLYPH.sub(
        lambda m: (
            f'<tg-emoji emoji-id="{EMOJI[m["glyph"]]}">{m[0]}</tg-emoji>' if m["glyph"] else m[0]
        ),
        text,
    )


def _dress_button(
    button: InlineKeyboardButton, *, colors: bool, emoji: bool
) -> InlineKeyboardButton:
    data = button.callback_data if isinstance(button.callback_data, str) else ""
    style, icon = next(
        ((style, icon) for pattern, style, icon in _ACTIONS if pattern.fullmatch(data)),
        (None, _SHARE if button.switch_inline_query is not None else None),
    )
    changes: dict[str, Any] = {}
    if colors and style:
        changes["style"] = style
    if emoji:
        if leading := _LEADING.match(button.text):
            icon = EMOJI.get(leading[1], _BACK)
            changes["text"] = button.text[leading.end() :]
        if icon:
            changes["icon_custom_emoji_id"] = icon
    if not changes:
        return button
    return InlineKeyboardButton.de_json({**button.to_dict(), **changes}, None)


def dress_markup(
    markup: InlineKeyboardMarkup, *, colors: bool = False, emoji: bool = False
) -> InlineKeyboardMarkup:
    """The same keyboard with the look added; `markup` itself if nothing changes."""
    changed = False
    rows = []
    for row in markup.inline_keyboard:
        rows.append([_dress_button(button, colors=colors, emoji=emoji) for button in row])
        changed |= any(new is not old for new, old in zip(rows[-1], row, strict=True))
    return InlineKeyboardMarkup(rows) if changed else markup


def _dress(call: dict[str, Any], *, colors: bool = False, emoji: bool = False) -> dict[str, Any]:
    """The same call with the look added; `call` itself if nothing changes."""
    if not colors and not emoji:
        return call
    changes: dict[str, Any] = {}
    markup = call.get("reply_markup")
    if isinstance(markup, InlineKeyboardMarkup):
        # Compare by identity: equal keyboards may still differ in colour and icon.
        if (dressed := dress_markup(markup, colors=colors, emoji=emoji)) is not markup:
            changes["reply_markup"] = dressed
    if emoji and call.get("parse_mode") == "HTML":
        for field in ("text", "caption"):
            old = call.get(field) or ""
            if (new := premium_html(old)) != old:
                changes[field] = new
    media = call.get("media")
    if emoji and isinstance(media, InputMediaPhoto) and media.parse_mode == "HTML":
        old = media.caption or ""
        if (new := premium_html(old)) != old:
            changes["media"] = InputMediaPhoto(media.media, caption=new, parse_mode="HTML")
    return {**call, **changes} if changes else call


class StyledBot(ExtBot):
    """Adds the optional look to messages; a refused emoji falls back to the normal one."""

    # One odd error must not cost everyone the emoji, but a bot that may not send
    # them should stop paying for two requests per message.
    MAX_REFUSALS = 3

    def __init__(self, *args: Any, colors: bool = False, emoji: bool = False, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self._colors = colors
        self._emoji = emoji
        self._refusals = 0

    async def _send(self, method, call: dict[str, Any]):
        normal = _dress(call, colors=self._colors)
        # Inline games are sent by the player, where owner Premium may not count.
        refused = self._refusals >= self.MAX_REFUSALS or call.get("inline_message_id")
        premium = _dress(normal, emoji=self._emoji and not refused)
        if premium is normal:
            return await method(**normal)
        try:
            result = await method(**premium)
        except BadRequest as exc:
            if "not modified" in str(exc).lower():
                raise
            result = await method(**normal)
            # The normal version worked, so the emoji were the problem.
            self._refusals += 1
            if self._refusals == self.MAX_REFUSALS:
                logger.warning("Premium emoji turned off until restart: %s", exc.message)
        else:
            self._refusals = 0
        return result

    async def send_message(self, **call):
        return await self._send(super().send_message, call)

    async def send_photo(self, **call):
        return await self._send(super().send_photo, call)

    async def edit_message_text(self, **call):
        return await self._send(super().edit_message_text, call)

    async def edit_message_caption(self, **call):
        return await self._send(super().edit_message_caption, call)

    async def edit_message_media(self, **call):
        return await self._send(super().edit_message_media, call)
