"""One test per fixed bug, driven through the real handlers where users meet it."""

import asyncio
import json
import re
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from telegram import Update
from telegram.error import BadRequest
from telegram.request import HTTPXRequest

from akinator_bot import app as app_module
from akinator_bot.app import _post_init, _post_shutdown, build_app, maintenance
from akinator_bot.broadcast import detect_parse_mode
from akinator_bot.handlers.admin import _parse_schedule_time
from akinator_bot.handlers.history import render_history_text
from akinator_bot.processing import OrderedUpdateProcessor
from akinator_bot.sessions import GamePhase


class Chat:
    """Feeds updates to the real application and records its Bot API calls."""

    def __init__(self, app):
        self.app = app
        self.calls = []
        self.fail = {}
        self._update_id = 0

    async def telegram(self, _request, url, method, request_data=None, **kwargs):
        endpoint = url.rsplit("/", 1)[-1]
        params = dict(request_data.parameters) if request_data else {}
        self.calls.append((endpoint, params))
        if endpoint in self.fail:
            code, description = self.fail[endpoint]
            body = {"ok": False, "error_code": code, "description": description}
            return code, json.dumps(body).encode()
        result = True
        if endpoint == "getMe":
            result = {"id": 100, "is_bot": True, "first_name": "Test", "username": "test_bot"}
        elif endpoint in {"sendMessage", "sendPhoto", "editMessageText"}:
            result = {"message_id": 50, "date": 1, "chat": {"id": 1, "type": "private"}}
        return 200, json.dumps({"ok": True, "result": result}).encode()

    async def _process(self, **payload):
        self._update_id += 1
        update = Update.de_json({"update_id": self._update_id, **payload}, self.app.bot)
        await self.app.process_update(update)

    async def send(self, text, *, user=2, chat=None, **extra):
        message = {
            "message_id": 5,
            "date": int(datetime.now(UTC).timestamp()),
            "chat": chat or {"id": user, "type": "private"},
            "from": {"id": user, "is_bot": False, "first_name": f"User{user}"},
            "text": text,
            **extra,
        }
        if text.startswith("/"):
            length = len(text.split()[0])
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": length}]
        await self._process(message=message)

    async def tap(self, data, *, user=2, **source):
        await self._process(
            callback_query={
                "id": "cb",
                "from": {"id": user, "is_bot": False, "first_name": f"User{user}"},
                "chat_instance": "chat",
                "data": data,
                **source,
            }
        )

    def sent(self, endpoint):
        return [params for name, params in self.calls if name == endpoint]


@pytest.fixture
async def chat(settings, monkeypatch):
    client = Chat(None)

    async def do_request(request, url, method, request_data=None, **kwargs):
        return await client.telegram(request, url, method, request_data, **kwargs)

    monkeypatch.setattr(HTTPXRequest, "do_request", do_request)
    client.app = build_app(settings)
    await client.app.initialize()
    await _post_init(client.app)
    yield client
    await client.app.shutdown()
    await _post_shutdown(client.app)


async def running_game(chat, user=2):
    await chat.app.bot_data["db"].upsert_user(user, first_name=f"User{user}")
    session = await chat.app.bot_data["sessions"].create(
        user, language="en", child_mode=True, chat_id=user, message_id=10, phase=GamePhase.PLAYING
    )
    await chat.app.bot_data["db"].start_game(session.session_id, user)
    return session


async def test_one_user_tapping_fast_does_not_block_everyone_else():
    processor = OrderedUpdateProcessor(2)
    release, other_done = asyncio.Event(), asyncio.Event()
    order = []

    async def tap(number):
        await release.wait()
        order.append(number)

    async def other():
        other_done.set()

    def update(update_id, user):
        return SimpleNamespace(update_id=update_id, effective_user=SimpleNamespace(id=user))

    flood = [
        asyncio.create_task(processor.process_update(update(i, 1), tap(i))) for i in range(1, 6)
    ]
    await asyncio.sleep(0)
    bystander = asyncio.create_task(processor.process_update(update(9, 2), other()))
    try:
        await asyncio.wait_for(other_done.wait(), 1)
    finally:
        release.set()
        await asyncio.gather(*flood, bystander)
    assert order == [1, 2, 3, 4, 5]


async def test_maintenance_survives_one_database_error(settings, monkeypatch):
    recovered = asyncio.Event()
    sleep = asyncio.sleep
    monkeypatch.setattr(app_module.asyncio, "sleep", lambda _: sleep(0))
    tasks = AsyncMock(side_effect=lambda *_: recovered.set())
    monkeypatch.setattr(app_module, "run_scheduled_tasks", tasks)
    app = SimpleNamespace(
        running=True,
        user_data={},
        chat_data={},
        bot_data={
            "settings": settings,
            "controller": SimpleNamespace(
                cleanup=AsyncMock(side_effect=[RuntimeError("database is locked")] + [None] * 1000)
            ),
            "db": SimpleNamespace(prune=AsyncMock(), ping=AsyncMock()),
        },
    )
    task = asyncio.create_task(maintenance(app))
    try:
        await asyncio.wait_for(recovered.wait(), 1)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def test_startup_retries_a_failed_first_connection(settings, monkeypatch):
    pytest.importorskip("fcntl")
    app = Mock()
    monkeypatch.setattr(app_module, "get_settings", lambda: settings)
    monkeypatch.setattr(app_module, "build_app", lambda _: app)
    app_module.run()
    assert app.run_polling.call_args.kwargs["bootstrap_retries"] > 0


async def test_history_button_works_under_a_game_photo(chat):
    photo = [{"file_id": "f", "file_unique_id": "u", "width": 1, "height": 1}]
    message = {"message_id": 10, "date": 1, "chat": {"id": 2, "type": "private"}, "photo": photo}
    await chat.tap("menu:history", message=message)
    assert not chat.sent("editMessageText")
    assert "Your recent games" in chat.sent("sendMessage")[-1]["text"]


@pytest.mark.parametrize("action", ["play", "history"])
async def test_buttons_under_an_inline_game_open_the_bot(chat, action):
    await chat.tap(f"menu:{action}", inline_message_id="inline-1")
    url = chat.sent("answerCallbackQuery")[-1]["url"]
    assert url == f"https://t.me/test_bot?start={action}"


async def test_history_deep_link_shows_history(chat):
    await chat.send("/start history")
    assert "Your recent games" in chat.sent("sendMessage")[-1]["text"]


async def test_play_during_a_game_says_so_instead_of_busy(chat):
    session = await running_game(chat)
    await chat.send("/play")
    text = chat.sent("sendMessage")[-1]["text"]
    assert "/cancel" in text and "busy" not in text
    assert chat.app.bot_data["sessions"].get_user_session(2) is session


async def test_play_when_the_bot_is_full_still_says_busy(chat):
    chat.app.bot_data["sessions"].max_sessions = 0
    await chat.send("/play")
    assert "busy" in chat.sent("sendMessage")[-1]["text"]


async def test_cancel_confirms_even_if_the_game_message_was_deleted(chat):
    await running_game(chat)
    gone = (400, "Bad Request: message to edit not found")
    chat.fail = {"editMessageMedia": gone, "editMessageCaption": gone}
    await chat.send("/cancel")
    assert chat.sent("sendMessage")[-1]["text"].startswith("Game cancelled.")
    assert chat.app.bot_data["sessions"].active_count == 0


async def test_game_starts_in_the_forum_topic_it_was_asked_in(chat):
    chat.app.bot_data["games"].start_akinator = AsyncMock(side_effect=RuntimeError("offline"))
    forum = {"id": -100, "type": "supergroup", "title": "Forum", "is_forum": True}
    await chat.send("/play", chat=forum, message_thread_id=77, is_topic_message=True)
    assert int(chat.sent("sendPhoto")[-1]["message_thread_id"]) == 77


@pytest.mark.parametrize("code", ["9" * 30, "777", "777_0123456789abcdef", "٧", "_"])
async def test_made_up_challenge_links_reveal_nothing(chat, code):
    await chat.app.bot_data["db"].upsert_user(777, first_name="Alice", username="alice_private")
    await chat.send(f"/start challenge_{code}")
    text = chat.sent("sendMessage")[-1]["text"]
    assert "alice_private" not in text and "Hello" in text


async def test_shared_challenge_link_works_and_cannot_be_moved_to_another_user(chat):
    await chat.app.bot_data["db"].upsert_user(777, first_name="Alice", username="alice")
    user = {"id": 777, "is_bot": False, "first_name": "Alice", "username": "alice"}
    await chat._process(inline_query={"id": "q", "from": user, "offset": "", "query": "result"})
    link = re.search(r"start=(challenge_\w+)", str(chat.sent("answerInlineQuery")[-1])).group(1)
    await chat.send(f"/start {link}")
    offer = chat.sent("sendMessage")[-1]
    assert "Challenge from @alice" in offer["text"]
    data = re.search(r"chp:\w+", str(offer["reply_markup"])).group()
    start = chat.app.bot_data["controller"].start = AsyncMock()
    message = {"message_id": 5, "date": 1, "chat": {"id": 2, "type": "private"}, "text": "x"}
    await chat.tap(data.replace("777", "778"), message=message)
    start.assert_not_awaited()
    await chat.tap(data, message=message)
    assert start.await_args.args[1].challenge_from == 777


@pytest.mark.parametrize("text", ["/report spam", "/report"])
async def test_banned_users_cannot_message_admins(chat, text):
    database = chat.app.bot_data["db"]
    await database.upsert_user(2, first_name="Spammer")
    await database.set_banned(2, True)
    await chat.send(text)
    await chat.send("more spam")
    assert await database.count_open_reports() == 0
    assert {int(params["chat_id"]) for params in chat.sent("sendMessage")} == {2}
    assert "restricted" in chat.sent("sendMessage")[-1]["text"]


async def test_a_ban_also_stops_a_report_that_was_already_started(chat):
    database = chat.app.bot_data["db"]
    await database.upsert_user(2, first_name="Spammer")
    await chat.send("/report")
    await database.set_banned(2, True)
    await chat.send("spam")
    assert await database.count_open_reports() == 0
    assert "restricted" in chat.sent("sendMessage")[-1]["text"]


async def test_a_banned_user_who_blocked_the_bot_causes_no_error(chat, caplog):
    await chat.app.bot_data["db"].upsert_user(2, first_name="Spammer")
    await chat.app.bot_data["db"].set_banned(2, True)
    chat.fail = {"sendMessage": (403, "Forbidden: bot was blocked by the user")}
    await chat.send("/report")
    assert chat.sent("sendMessage")
    assert not [record for record in caplog.records if record.levelname == "ERROR"]


@pytest.mark.parametrize("period", ["all", "day"])
@pytest.mark.parametrize("category", ["correct_guess", "win_rate", "current_streak"])
async def test_banned_users_are_not_ranked(database, category, period):
    for uid in (1, 2):
        await database.upsert_user(uid, first_name=f"U{uid}")
        await database.start_game(f"g{uid}", uid)
        await database.finish_game(f"g{uid}", "correct")
    await database.set_banned(2, True)
    ranked = await database.leaderboard(category, period=period)
    assert [entry.user_id for entry in ranked] == [1]


async def test_a_failed_write_does_not_block_later_games(database):
    await database.upsert_user(2, first_name="Player")
    with pytest.raises(OverflowError):
        await database.set_banned(2**70, True)
    assert await database.start_game("next", 2)


async def test_stale_taps_do_not_redraw_a_current_board(game):
    controller = game.controller
    await controller.render(None, game.session)
    for _ in range(5):
        assert not await controller.action(None, game.session, 99, "0")
    assert game.renderer.edit.await_count == 1


async def test_stale_tap_repairs_a_board_that_failed_to_draw(game):
    game.renderer.edit.side_effect = RuntimeError("Telegram unavailable")
    with pytest.raises(RuntimeError):
        await game.controller.render(None, game.session)
    game.renderer.edit.side_effect = None
    await game.controller.action(None, game.session, 99, "0")
    assert game.renderer.edit.await_count == 2


def test_broadcast_with_only_a_premium_emoji_is_sent_as_html():
    assert detect_parse_mode('<tg-emoji emoji-id="5">👍</tg-emoji> Back soon') == "HTML"


async def test_history_shows_a_pending_guess_as_playing(database):
    await database.upsert_user(2, first_name="Player")
    await database.start_game("g", 2)
    await database.record_action("g", 0, 1, "proposition")
    text = await render_history_text(database, 2)
    assert "playing" in text and "GAME_STATUS" not in text


async def test_back_online_goes_to_exactly_the_people_who_were_told(settings):
    app = build_app(settings)
    database = app.bot_data["db"]
    await database.connect()
    for uid in (1, 2, 3, 4):
        await database.upsert_user(uid, first_name=f"U{uid}")
    await database.set_language(2, "de")
    await database.set_language(4, "es")

    async def last_seen(uid, days):
        await database.conn.execute(
            "UPDATE users SET last_seen_at=strftime('%Y-%m-%dT%H:%M:%S+00:00','now',?) "
            "WHERE user_id=?",
            (f"-{days} day", uid),
        )
        await database.conn.commit()

    for uid in (2, 3, 4):
        await last_seen(uid, 30)
    await database.announce_maintenance("active:7")  # User 1.
    await database.announce_maintenance("lang:de")  # User 2.
    # During the downtime, user 1 leaves the "active" group and user 3 joins it.
    await last_seen(1, 8)
    await last_seen(3, 0)
    app.bot = SimpleNamespace(
        get_me=AsyncMock(return_value=SimpleNamespace(username="fixture")),
        send_message=AsyncMock(),
    )
    try:
        await _post_init(app)
        await asyncio.gather(*app.bot_data["background_tasks"])
        told = [call.kwargs["chat_id"] for call in app.bot.send_message.await_args_list]
        assert sorted(told) == [1, 2]
    finally:
        await _post_shutdown(app)


async def test_unknown_audience_is_an_error_not_everyone(database):
    await database.upsert_user(1, first_name="U1")
    with pytest.raises(ValueError, match="language:de"):
        await database.list_user_ids("language:de")


async def test_new_users_get_the_interface_in_the_default_language(database):
    user = await database.ensure_user(7, first_name="Neu", default_aki_lang="de")
    assert (user.aki_lang, user.ui_lang) == ("de", "de")


async def test_broken_streak_is_not_shown_or_ranked(database):
    for uid, days in ((1, 0), (2, 1), (3, 5)):
        await database.upsert_user(uid, first_name=f"U{uid}")
        await database.conn.execute(
            "UPDATE users SET current_streak=9, longest_streak=9, "
            "last_played_day=date('now', ?) WHERE user_id=?",
            (f"-{days} day", uid),
        )
    await database.conn.commit()
    assert [(await database.get_user(uid)).current_streak for uid in (1, 2, 3)] == [9, 9, 0]
    assert (await database.get_user(3)).longest_streak == 9
    ranked = await database.leaderboard("current_streak")
    assert {entry.user_id for entry in ranked} == {1, 2}


async def test_chat_streak_board_only_lists_players_of_that_chat(database):
    for uid, chat_id in ((1, -100), (2, -200)):
        await database.upsert_user(uid, first_name=f"U{uid}")
        await database.start_game(f"game{uid}", uid, chat_id=chat_id)
    in_chat = await database.leaderboard("current_streak", chat_id=-100)
    assert [entry.user_id for entry in in_chat] == [1]
    assert len(await database.leaderboard("current_streak")) == 2


async def test_admin_is_told_when_a_report_reply_was_not_delivered(chat):
    database = chat.app.bot_data["db"]
    await database.upsert_user(2, first_name="Player")
    report_id = await database.add_report(2, "broken")
    bot = SimpleNamespace(send_message=AsyncMock(side_effect=BadRequest("Chat not found")))
    message = SimpleNamespace(reply_text=AsyncMock())
    update = SimpleNamespace(
        message=message,
        effective_user=SimpleNamespace(id=1),
        effective_chat=SimpleNamespace(type="private"),
    )
    from akinator_bot.handlers.admin import receive_report_reply

    context = SimpleNamespace(application=chat.app, bot=bot)
    await receive_report_reply(update, context, {"report_id": report_id}, "fixed")
    answer = message.reply_text.await_args.args[0]
    assert "not delivered" in answer and "Reply sent" not in answer


async def test_broadcast_prompt_shows_readable_tags(chat):
    await chat.send("/broadcast", user=1)
    prompt = chat.sent("sendMessage")[-1]
    assert "<b>" in prompt["text"] and "&lt;" not in prompt["text"]
    assert "parse_mode" not in prompt


@pytest.mark.parametrize("raw", ["999999999999d", "9999999d", "99999999999999999999h"])
def test_absurd_schedule_time_is_invalid_not_a_crash(raw):
    assert _parse_schedule_time(raw) is None
