import json
from unittest.mock import AsyncMock

from telegram import Update
from telegram.request import HTTPXRequest

from akinator_bot.app import _post_init, _post_shutdown, build_app
from akinator_bot.keyboards import play_keyboard
from akinator_bot.presentation import Renderer, Screen
from akinator_bot.rich_inline import build_rich_html
from akinator_bot.sessions import GameSession


def test_build_rich_html_embeds_buttons_and_preserves_paragraphs():
    rich = build_rich_html(
        "<b>Q1</b> | 10%\n\nIs it real?",
        play_keyboard("sid", 2),
    )
    assert rich.startswith("<p><b>Q1</b> | 10%</p><p>Is it real?</p>")
    assert '<tg-button type="callback_data" data="a:sid:2:0">Yes</tg-button>' in rich
    assert '<tg-button-row align="center">' in rich
    assert rich.count("<tg-button ") == 7


async def test_rich_inline_render_uses_raw_edit(settings):
    renderer = Renderer(settings)
    bot = AsyncMock()
    session = GameSession("sid", 1, inline_message_id="inline", rich_inline=True)
    await renderer.edit(
        bot, session, Screen("Question <b>1</b>\n\nNext?", keyboard=play_keyboard("sid", 0))
    )
    bot._post.assert_awaited_once()
    endpoint, data = bot._post.await_args.args
    assert endpoint == "editMessageText"
    assert data["inline_message_id"] == "inline"
    rich = json.loads(data["rich_message"])["html"]
    assert "<p>Question <b>1</b></p><p>Next?</p>" in rich
    assert '<tg-button type="callback_data" data="a:sid:0:0">Yes</tg-button>' in rich
    bot.edit_message_text.assert_not_awaited()


async def test_rich_inline_render_falls_back_to_regular_keyboard(settings):
    renderer = Renderer(settings)
    bot = AsyncMock()
    bot._post.side_effect = RuntimeError("rich unavailable")
    session = GameSession("sid", 1, inline_message_id="inline", rich_inline=True)
    await renderer.edit(bot, session, Screen("Question", keyboard=play_keyboard("sid", 0)))
    assert session.rich_inline is False
    bot.edit_message_text.assert_awaited_once()


async def test_inline_query_returns_rich_button_message(settings, monkeypatch):
    calls = []

    async def telegram(self, url, method, request_data=None, **kwargs):
        endpoint = url.rsplit("/", 1)[-1]
        params = dict(request_data.parameters) if request_data else {}
        calls.append((endpoint, params))
        if endpoint == "getMe":
            result = {"id": 100, "is_bot": True, "first_name": "Test", "username": "test_bot"}
        else:
            result = True
        return 200, json.dumps({"ok": True, "result": result}).encode()

    monkeypatch.setattr(HTTPXRequest, "do_request", telegram)
    app = build_app(settings)
    await app.initialize()
    await _post_init(app)
    await app.start()
    try:
        payload = {
            "update_id": 1,
            "inline_query": {
                "id": "iq1",
                "from": {"id": 5, "is_bot": False, "first_name": "Player"},
                "query": "play",
                "offset": "",
            },
        }
        await app.process_update(Update.de_json(payload, app.bot))
        answer_calls = [params for endpoint, params in calls if endpoint == "answerInlineQuery"]
        assert answer_calls
        results = json.loads(answer_calls[-1]["results"])
        assert results[0]["type"] == "article"
        rich_html = results[0]["input_message_content"]["rich_message"]["html"]
        assert (
            '<tg-button type="callback_data" data="is:pending:5">Start game</tg-button>'
            in rich_html
        )
        assert "<p>" in rich_html
        assert json.loads(answer_calls[-1]["button"])["text"] == "Open bot"
    finally:
        await app.stop()
        await _post_shutdown(app)
