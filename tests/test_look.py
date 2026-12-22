"""BUTTON_COLORS and EMOJI only change the look; texts, layout and actions stay."""

import re
from dataclasses import replace
from pathlib import Path

import pytest
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto
from telegram.error import BadRequest
from test_game_flow import buttons, question, text_message
from test_regressions import chat, running_game  # noqa: F401  (chat is a fixture)

from akinator_bot.config import Settings
from akinator_bot.i18n import CATALOG
from akinator_bot.keyboards import (
    challenge_keyboard,
    childmode_keyboard,
    play_keyboard,
    result_keyboard,
    running_game_keyboard,
    start_keyboard,
    win_keyboard,
)
from akinator_bot.look import EMOJI, dress_markup, premium_html

REFUSED = (400, "Bad Request: DOCUMENT_INVALID")
SYMBOLS = re.compile("[\u2300-\u23ff\u2600-\u27bf\U0001f000-\U0001faff]")


@pytest.fixture
def look():
    return {"emoji": True}


@pytest.fixture
def settings(settings, look):
    return replace(settings, **look)


def flat(markup):
    return [button for row in markup.inline_keyboard for button in row]


def without_look(markup):
    look = {"style", "icon_custom_emoji_id"}
    return [
        [{k: v for k, v in button.to_dict().items() if k not in look} for button in row]
        for row in markup.inline_keyboard
    ]


# Colours


@pytest.mark.parametrize(
    ("markup", "expected"),
    [
        (play_keyboard("sid"), ["success", "danger", None, None, None, None, None]),
        (win_keyboard("sid"), ["success", "danger"]),
        (running_game_keyboard("sid"), ["primary", "danger"]),
        (childmode_keyboard(True), ["success", None, None]),
        (childmode_keyboard(False), ["success", None, None]),
        (challenge_keyboard("777_0123456789abcdef"), ["primary"]),
    ],
)
def test_colours_change_only_the_style(markup, expected):
    result = dress_markup(markup, colors=True)
    assert [button.style for button in flat(result)] == expected
    assert without_look(result) == without_look(markup)


@pytest.mark.parametrize(
    "look",
    [{"button_colors": colors, "emoji": emoji} for colors in (0, 1) for emoji in (0, 1)],
)
async def test_each_flag_reaches_every_screen_on_its_own(chat, look):  # noqa: F811
    session = await running_game(chat)
    session.aki = question()
    await chat.app.bot_data["controller"].render(chat.app.bot, session)
    await chat.tap("menu:home", message=text_message())
    await chat.send("/play")
    shown = [
        buttons(chat.sent("editMessageMedia")[-1])[0],
        buttons(chat.sent("editMessageText")[-1])[0],
        buttons(chat.sent("sendMessage")[-1])[1],
    ]
    colours = ["success", "primary", "danger"] if look["button_colors"] else [None] * 3
    assert [button.get("style") for button in shown] == colours
    assert all(("icon_custom_emoji_id" in button) == bool(look["emoji"]) for button in shown)


@pytest.mark.parametrize("look", [{"button_colors": True, "emoji": True}])
async def test_inline_games_get_colours_but_no_premium_emoji(chat, look):  # noqa: F811
    await chat.app.bot.edit_message_text(
        inline_message_id="i", text="🔥", parse_mode="HTML", reply_markup=play_keyboard("s")
    )
    sent = chat.sent("editMessageText")[-1]
    assert buttons(sent)[0]["style"] == "success"
    assert "emoji" not in str(sent)


# Premium emoji


def test_text_keeps_the_normal_emoji_as_the_fallback():
    assert premium_html("🔥 <b>5</b> ⚠️ x") == (
        f'<tg-emoji emoji-id="{EMOJI["🔥"]}">🔥</tg-emoji> <b>5</b> '
        f'<tg-emoji emoji-id="{EMOJI["⚠"]}">⚠️</tg-emoji> x'
    )


@pytest.mark.parametrize(
    "text",
    [
        "<code>🔥 name</code>",
        "<pre>🔥\n🎮</pre>",
        "<pre>🔥<code>x</code>🔥</pre>",
        '<a href="https://x.y">🔥 link</a>',
        '<a href="https://x.y/🔥">link</a>',
        "❤️‍🔥",
        '<tg-emoji emoji-id="1">🔥</tg-emoji> 🎮',
        "no emoji",
    ],
)
def test_text_that_must_not_change(text):
    assert premium_html(text) == text


@pytest.mark.parametrize("code", sorted(CATALOG))
def test_every_emoji_in_the_catalogs_has_a_premium_version(code):
    assert set(SYMBOLS.findall("".join(CATALOG[code].values()))) <= set(EMOJI)


def test_every_emoji_in_the_code_has_a_premium_version():
    package = Path(__file__).parents[1] / "src" / "akinator_bot"
    if not package.is_dir():
        pytest.skip("the image ships the installed package only")
    used = {s for path in package.rglob("*.py") for s in SYMBOLS.findall(path.read_text("utf-8"))}
    assert used - set(EMOJI) == {"🟢"}  # The status dot needs its colour.


@pytest.mark.parametrize(
    "markup",
    [
        play_keyboard("s"),
        result_keyboard(),
        start_keyboard("bot"),
        challenge_keyboard("777_0123456789abcdef"),
    ],
)
def test_every_main_button_gets_an_icon_and_keeps_its_action(markup):
    result = dress_markup(markup, emoji=True)
    assert all(button.icon_custom_emoji_id for button in flat(result))
    assert without_look(result) == without_look(markup)


def test_emoji_in_a_button_moves_to_its_icon():
    markup = InlineKeyboardMarkup(
        [[InlineKeyboardButton(text, callback_data="d") for text in ("📬 Reports (2)", "‹ Back")]]
    )
    assert [b.text for b in flat(dress_markup(markup, emoji=True))] == ["Reports (2)", "Back"]


async def test_premium_emoji_reach_message_text(chat):  # noqa: F811
    await chat.send("/admin", user=1)
    assert "<tg-emoji" in chat.sent("sendMessage")[-1]["text"]


async def test_premium_emoji_reach_photo_captions(chat):  # noqa: F811
    media = InputMediaPhoto("photo", caption="🔥 Guess", parse_mode="HTML")
    await chat.app.bot.edit_message_media(chat_id=2, message_id=1, media=media)
    assert "<tg-emoji" in str(chat.sent("editMessageMedia")[-1]["media"])


async def test_an_unchanged_message_is_not_sent_twice(chat):  # noqa: F811
    chat.fail = {"editMessageText": (400, "Bad Request: message is not modified")}
    with pytest.raises(BadRequest, match="not modified"):
        await chat.app.bot.edit_message_text(chat_id=2, message_id=1, text="🔥", parse_mode="HTML")
    assert len(chat.sent("editMessageText")) == 1


@pytest.fixture
def refuse(chat, monkeypatch):  # noqa: F811
    """Telegram refuses premium emoji while `refuse.on` is true."""
    real = chat.telegram

    class Refusal:
        on = True

    async def telegram(request, url, method, request_data=None, **kwargs):
        premium = request_data and "emoji" in str(request_data.parameters)
        chat.fail = {"sendMessage": REFUSED} if premium and Refusal.on else {}
        return await real(request, url, method, request_data, **kwargs)

    monkeypatch.setattr(chat, "telegram", telegram)
    return Refusal


async def test_refused_emoji_fall_back_and_stop_after_three_in_a_row(chat, refuse):  # noqa: F811
    for _ in range(5):
        await chat.send("/start")
    sent = ["emoji" in str(message) for message in chat.sent("sendMessage")]
    assert sent == [True, False] * 3 + [False] * 2


async def test_single_refusals_do_not_turn_the_emoji_off(chat, refuse):  # noqa: F811
    for _ in range(4):
        refuse.on = True
        await chat.send("/start")
        refuse.on = False
        await chat.send("/start")
    assert "emoji" in str(chat.sent("sendMessage")[-1])


async def test_other_errors_do_not_turn_the_emoji_off(chat):  # noqa: F811
    chat.fail = {"sendMessage": (400, "Bad Request: chat not found")}
    for _ in range(4):
        await chat.send("/start")
    chat.fail = {}
    await chat.send("/start")
    assert "icon_custom_emoji_id" in str(chat.sent("sendMessage")[-1])


async def test_a_message_without_emoji_is_not_sent_twice(chat):  # noqa: F811
    chat.fail = {"sendMessage": (400, "Bad Request: chat not found")}
    await chat.send("/cancel")
    assert len(chat.sent("sendMessage")) == 1


@pytest.mark.parametrize(("raw", "expected"), [(None, False), ("true", True), ("false", False)])
@pytest.mark.parametrize(
    ("name", "field"), [("BUTTON_COLORS", "button_colors"), ("EMOJI", "emoji")]
)
def test_flags_are_off_unless_enabled(monkeypatch, name, field, raw, expected):
    monkeypatch.setenv("BOT_TOKEN", "123456:fixture")
    monkeypatch.delenv(name, raising=False)
    if raw:
        monkeypatch.setenv(name, raw)
    assert getattr(Settings.from_env(), field) is expected
