"""Raw Bot API helpers for rich inline messages (Bot API 10.1+).

python-telegram-bot 22.8 supports Bot API 10.0 natively. These helpers keep
rich inline gameplay isolated so it can be replaced with native PTB objects
once the library adds InputRichMessageContent / rich_message support.
"""

from __future__ import annotations

import html
import json
import logging
from typing import Any

from telegram.error import BadRequest

logger = logging.getLogger(__name__)


def _paragraphs(text: str) -> str:
    source = (text or "").replace("\r\n", "\n").strip()
    if not source:
        return ""
    parts = [p.strip() for p in source.split("\n\n") if p.strip()]
    rendered = []
    for part in parts:
        rendered.append("<p>" + part.replace("\n", "<br>") + "</p>")
    return "".join(rendered)


def _button_html(button: Any) -> str | None:
    label = html.escape(str(button.text or ""))
    if getattr(button, "callback_data", None) is not None:
        data = html.escape(str(button.callback_data), quote=True)
        return f'<tg-button type="callback_data" data="{data}">{label}</tg-button>'
    if getattr(button, "url", None):
        url = html.escape(str(button.url), quote=True)
        return f'<tg-button type="url" url="{url}">{label}</tg-button>'
    if getattr(button, "switch_inline_query", None) is not None:
        query = html.escape(str(button.switch_inline_query), quote=True)
        return f'<tg-button type="switch_inline_query" query="{query}">{label}</tg-button>'
    if getattr(button, "switch_inline_query_current_chat", None) is not None:
        query = html.escape(str(button.switch_inline_query_current_chat), quote=True)
        return (
            f'<tg-button type="switch_inline_query_current_chat" query="{query}">'
            f"{label}</tg-button>"
        )
    if getattr(button, "copy_text", None) is not None:
        copy_text = getattr(button.copy_text, "text", "")
        text_attr = html.escape(str(copy_text), quote=True)
        return f'<tg-button type="copy_text" text="{text_attr}">{label}</tg-button>'
    return None


def keyboard_to_rich_html(keyboard: Any) -> str:
    if keyboard is None:
        return ""
    rows = getattr(keyboard, "inline_keyboard", None) or []
    out: list[str] = []
    for row in rows:
        buttons = [rendered for button in row if (rendered := _button_html(button))]
        if buttons:
            out.append('<tg-button-row align="center">' + "".join(buttons) + "</tg-button-row>")
    return "".join(out)


def build_rich_html(text: str, keyboard: Any = None) -> str:
    return _paragraphs(text) + keyboard_to_rich_html(keyboard)


def rich_inline_result(
    result_id: str,
    *,
    title: str,
    description: str,
    text: str,
    keyboard: Any = None,
) -> dict[str, Any]:
    return {
        "type": "article",
        "id": result_id,
        "title": title,
        "description": description,
        "input_message_content": {"rich_message": {"html": build_rich_html(text, keyboard)}},
    }


async def answer_inline_query_rich(
    bot: Any,
    *,
    inline_query_id: str,
    results: list[dict[str, Any]],
    cache_time: int = 5,
    is_personal: bool = True,
    button: dict[str, Any] | None = None,
) -> Any:
    data: dict[str, Any] = {
        "inline_query_id": inline_query_id,
        "results": json.dumps(results, ensure_ascii=False),
        "cache_time": cache_time,
        "is_personal": is_personal,
    }
    if button is not None:
        data["button"] = json.dumps(button, ensure_ascii=False)
    return await bot._post("answerInlineQuery", data)


async def edit_rich_inline_message(bot: Any, inline_message_id: str, html_text: str) -> None:
    try:
        await bot._post(
            "editMessageText",
            {
                "inline_message_id": inline_message_id,
                "rich_message": json.dumps({"html": html_text}, ensure_ascii=False),
            },
        )
    except BadRequest as exc:
        if "not modified" in str(exc).lower():
            return
        raise
