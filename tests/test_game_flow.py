"""Continue or cancel a running game, and Back from every menu screen."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from test_regressions import chat, running_game  # noqa: F401  (chat is a fixture)

from akinator_bot.handlers.common import challenge_code
from akinator_bot.keyboards import running_game_keyboard


def buttons(params):
    markup = params["reply_markup"]
    if isinstance(markup, str):
        markup = json.loads(markup)
    return [button for row in markup["inline_keyboard"] for button in row]


def text_message(message_id=50, user=2):
    return {
        "message_id": message_id,
        "date": 1,
        "chat": {"id": user, "type": "private"},
        "text": "x",
    }


def prompt(session):
    """The message /play sends during a game, as Telegram returns it with a tap."""
    rows = running_game_keyboard(session.session_id).to_dict()
    return {**text_message(), "reply_markup": rows}


def question():
    return SimpleNamespace(
        question="Is it real?",
        step=3,
        progression="40",
        akinator_image_url=None,
        close=AsyncMock(),
    )


async def test_play_during_a_game_offers_continue_and_cancel(chat):  # noqa: F811
    session = await running_game(chat)
    await chat.send("/play")
    data = [button["callback_data"] for button in buttons(chat.sent("sendMessage")[-1])]
    assert data == [f"g:c:{session.session_id}", f"g:x:{session.session_id}"]


async def test_continue_moves_the_game_to_a_new_message(chat):  # noqa: F811
    session = await running_game(chat)
    session.aki = question()
    revision = session.revision
    await chat.tap(f"g:c:{session.session_id}", message=prompt(session))
    assert (session.message_id, session.revision) == (50, revision)
    assert "Is it real?" in str(chat.sent("editMessageMedia")[-1]["media"])
    assert chat.sent("deleteMessage")[-1]["message_id"] == 50
    # The old board loses its buttons.
    assert [params["message_id"] for params in chat.sent("editMessageReplyMarkup")] == [10]
    assert chat.app.bot_data["sessions"].get_user_session(2) is session


@pytest.mark.parametrize("choice", ["c", "x"])
async def test_a_late_tap_on_the_prompt_still_works(chat, choice):  # noqa: F811
    session = await running_game(chat)
    session.aki = question()
    chat.fail = {"answerCallbackQuery": (400, "Bad Request: query is too old")}
    await chat.tap(f"g:{choice}:{session.session_id}", message=prompt(session))
    if choice == "c":
        assert session.message_id == 50
    else:
        assert chat.app.bot_data["sessions"].active_count == 0


@pytest.mark.parametrize("data", ["a:{sid}:0:0", "x:{sid}"])
async def test_a_late_tap_on_the_board_still_counts(chat, data):  # noqa: F811
    session = await running_game(chat)
    session.aki = question()
    controller = chat.app.bot_data["controller"]
    controller.action, controller.cancel = AsyncMock(), AsyncMock()
    chat.fail = {"answerCallbackQuery": (400, "Bad Request: query is too old")}
    await chat.tap(data.format(sid=session.session_id), message=text_message(10))
    used = controller.action if data.startswith("a") else controller.cancel
    used.assert_awaited_once()


@pytest.mark.parametrize(
    ("data", "endpoint"),
    [
        ("menu:home", "editMessageText"),
        ("lead:all:g:correct_guess:0", "editMessageText"),
        ("lang:de", "editMessageText"),
        ("theme:a", "editMessageText"),
        ("child:0", "editMessageText"),
        ("report:new", "sendMessage"),
    ],
)
async def test_a_late_tap_on_a_menu_still_opens_the_screen(chat, data, endpoint):  # noqa: F811
    chat.fail = {"answerCallbackQuery": (400, "Bad Request: query is too old")}
    await chat.tap(data, message=text_message())
    assert chat.sent(endpoint)


async def test_a_late_tap_on_a_challenge_still_starts_the_game(chat):  # noqa: F811
    code = challenge_code(SimpleNamespace(application=chat.app), 777)
    start = chat.app.bot_data["controller"].start = AsyncMock()
    chat.fail = {"answerCallbackQuery": (400, "Bad Request: query is too old")}
    await chat.tap(f"chp:{code}", message=text_message())
    assert start.await_args.args[1].challenge_from == 777


@pytest.mark.parametrize("choice", ["c", "x"])
async def test_the_prompt_buttons_only_work_on_the_prompt(chat, choice):  # noqa: F811
    session = await running_game(chat)
    session.aki = question()
    await chat.tap(f"g:{choice}:{session.session_id}", message=text_message(777))
    assert not chat.sent("deleteMessage") and not chat.sent("editMessageText")
    assert not chat.sent("sendPhoto")
    assert chat.app.bot_data["sessions"].get_user_session(2) is session


async def test_a_failed_continue_leaves_the_old_board_playable(chat):  # noqa: F811
    session = await running_game(chat)
    session.aki = question()
    chat.fail = {"editMessageMedia": (502, "Bad Gateway")}
    await chat.tap(f"g:c:{session.session_id}", message=prompt(session))
    assert (session.chat_id, session.message_id) == (2, 10)
    assert [params["message_id"] for params in chat.sent("deleteMessage")] == [50]
    assert not chat.sent("editMessageReplyMarkup")


async def test_cancel_from_the_prompt_ends_the_game(chat):  # noqa: F811
    session = await running_game(chat)
    await chat.tap(f"g:x:{session.session_id}", message=prompt(session))
    assert chat.app.bot_data["sessions"].active_count == 0
    shown = chat.sent("editMessageText")[-1]
    assert "cancelled" in shown["text"].lower()
    assert "menu:play" in [button.get("callback_data") for button in buttons(shown)]


async def test_only_the_player_can_use_the_prompt(chat):  # noqa: F811
    session = await running_game(chat)
    await chat.tap(f"g:x:{session.session_id}", user=3, message=prompt(session))
    assert chat.sent("answerCallbackQuery")[-1]["show_alert"]
    assert chat.app.bot_data["sessions"].get_user_session(2) is session


@pytest.mark.parametrize("screen", ["me", "history", "lang", "theme", "child", "lead"])
async def test_every_menu_screen_has_a_way_back(chat, screen):  # noqa: F811
    await chat.tap(f"menu:{screen}", message=text_message())
    assert buttons(chat.sent("editMessageText")[-1])[-1]["callback_data"] == "menu:home"


@pytest.mark.parametrize("choice", ["lang:de", "theme:a", "child:0"])
async def test_saved_settings_have_a_way_back(chat, choice):  # noqa: F811
    await chat.tap(choice, message=text_message())
    assert buttons(chat.sent("editMessageText")[-1])[-1]["callback_data"] == "menu:home"


@pytest.mark.parametrize("command", ["/me", "/history"])
async def test_strangers_in_a_group_get_no_button_to_replace_a_profile(chat, command):  # noqa: F811
    await chat.send(command)
    assert buttons(chat.sent("sendMessage")[-1])[-1]["callback_data"] == "menu:home"
    await chat.send(command, chat={"id": -100, "type": "group", "title": "Group"})
    assert "reply_markup" not in chat.sent("sendMessage")[-1]


async def test_back_shows_the_start_screen(chat):  # noqa: F811
    await chat.tap("menu:home", message=text_message())
    shown = chat.sent("editMessageText")[-1]
    assert "User2" in shown["text"]
    assert "menu:play" in [button.get("callback_data") for button in buttons(shown)]
