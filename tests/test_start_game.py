"""Private and inline games start through one path and follow the same rules."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from test_game_flow import question, text_message
from test_regressions import chat, running_game  # noqa: F401  (chat is a fixture)

from akinator_bot.sessions import GamePhase

PLACES = ["private", "inline"]


@pytest.fixture
def start(chat):  # noqa: F811
    async def start_akinator(session):
        session.aki, session.phase = question(), GamePhase.PLAYING

    chat.app.bot_data["games"].start_akinator = start_akinator

    async def tap_start(place):
        if place == "inline":
            await chat.tap("is:pending:2", inline_message_id="invite")
        else:
            await chat.send("/play")

    return tap_start


def last_answer(chat):  # noqa: F811
    """What the player was told: an alert for a button, a message for a command."""
    alerts = [a["text"] for a in chat.sent("answerCallbackQuery") if a.get("text")]
    return alerts[-1] if alerts else chat.sent("sendMessage")[-1]["text"]


@pytest.mark.parametrize("place", PLACES)
async def test_a_start_shows_the_first_question(chat, start, place):  # noqa: F811
    await start(place)
    board = chat.sent("editMessageText" if place == "inline" else "editMessageMedia")[-1]
    assert "Is it real?" in str(board)
    session = chat.app.bot_data["sessions"].get_user_session(2)
    assert session.phase == GamePhase.PLAYING
    assert session.is_inline == (place == "inline")


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize(
    ("reason", "told"), [("banned", "restricted"), ("running", "/cancel"), ("full", "busy")]
)
async def test_every_refusal_reads_the_same_everywhere(  # noqa: PLR0913
    chat,  # noqa: F811
    start,
    place,
    reason,
    told,
):
    manager = chat.app.bot_data["sessions"]
    running = await running_game(chat) if reason == "running" else None
    if reason == "banned":
        await chat.app.bot_data["db"].upsert_user(2, first_name="User2")
        await chat.app.bot_data["db"].set_banned(2, True)
    elif reason == "full":
        manager.max_sessions = 0
    await start(place)
    assert told in last_answer(chat)
    assert manager.get_user_session(2) is running
    assert not chat.sent("sendPhoto") and not chat.sent("editMessageText")


async def test_a_refused_invitation_can_still_be_used_later(chat, start):  # noqa: F811
    manager = chat.app.bot_data["sessions"]
    manager.max_sessions = 0
    await start("inline")
    manager.max_sessions = 1
    await start("inline")
    assert manager.active_count == 1


async def test_an_invitation_starts_only_one_game(chat, start):  # noqa: F811
    await start("inline")
    await chat.send("/cancel")
    await start("inline")
    assert "already used" in last_answer(chat)
    assert chat.app.bot_data["sessions"].active_count == 0


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("broken", ["telegram", "akinator"])
async def test_a_failed_start_does_not_block_the_next_one(chat, start, place, broken):  # noqa: F811
    games, start_akinator = chat.app.bot_data["games"], chat.app.bot_data["games"].start_akinator
    if broken == "telegram":
        chat.fail = {"sendPhoto": (502, "Bad Gateway"), "editMessageText": (502, "Bad Gateway")}
    else:
        games.start_akinator = AsyncMock(side_effect=RuntimeError("offline"))
    await start(place)
    assert chat.app.bot_data["sessions"].active_count == 0
    chat.fail, games.start_akinator = {}, start_akinator
    await start("private")
    assert chat.app.bot_data["sessions"].active_count == 1


async def test_a_spinner_error_does_not_cost_the_inline_game(chat, start):  # noqa: F811
    chat.fail = {"answerCallbackQuery": (400, "Bad Request: query is too old")}
    await start("inline")
    assert chat.app.bot_data["sessions"].get_user_session(2).phase == GamePhase.PLAYING


@pytest.mark.parametrize("data", ["a:abcd1234:0", "w:abcd1234:y", "is:abcd1234"])
async def test_buttons_from_older_versions_say_the_game_is_over(chat, data):  # noqa: F811
    await chat.tap(data, message=text_message(10))
    assert "expired" in last_answer(chat)


@pytest.mark.parametrize("data", ["is:pending:2", "a:{sid}:0:0", "x:{sid}", "g:c:{sid}"])
async def test_strangers_hear_in_their_language_that_it_is_not_their_game(chat, data):  # noqa: F811
    session = await running_game(chat)
    await chat.app.bot_data["db"].upsert_user(3, first_name="Hans")
    await chat.app.bot_data["db"].set_language(3, "de")
    source = {"inline_message_id": "i"} if data.startswith("is") else {"message": text_message(10)}
    await chat.tap(data.format(sid=session.session_id), user=3, **source)
    alert = chat.sent("answerCallbackQuery")[-1]
    assert "nicht dein Spiel" in alert["text"] or "nicht Ihr Spiel" in alert["text"]
    assert "@test_bot" in alert["text"]


async def test_challenge_results_use_each_readers_language(chat):  # noqa: F811
    database = chat.app.bot_data["db"]
    for uid, name, lang in ((2, "Bob", "en"), (3, "Hans", "de")):
        await database.upsert_user(uid, first_name=name)
        await database.set_language(uid, lang)
    session = SimpleNamespace(session_id="s", user_id=2, challenge_from=3, questions=7)
    await chat.app.bot_data["controller"]._notify_challenge(chat.app.bot, session, "correct")
    sent = {int(message["chat_id"]): message["text"] for message in chat.sent("sendMessage")}
    assert "Challenge result" in sent[2]
    assert "Bob</b>: ✅ correct · questions answered: 7" in sent[2]
    assert "Challenge-Ergebnis" in sent[3] and ": 7" in sent[3]
    assert "Hans</b>: —" in sent[2] and "correct" not in sent[3]
