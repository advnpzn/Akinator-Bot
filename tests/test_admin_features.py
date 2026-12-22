import asyncio
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telegram import Update
from telegram.error import Forbidden, RetryAfter
from telegram.request import HTTPXRequest

from akinator_bot.app import _post_init, _post_shutdown, build_app
from akinator_bot.broadcast import deliver_broadcast, detect_parse_mode


def test_detect_parse_mode_only_for_known_html_tags():
    assert detect_parse_mode("plain text with < 3 and & chars") is None
    assert detect_parse_mode("<b>bold</b>") == "HTML"


async def test_reports_broadcasts_and_state_persist(database):
    await database.upsert_user(1, first_name="Alice", username="alice")
    report_id = await database.add_report(
        1, "Game broke", category="RuntimeError", context='{"session_id":"abc"}'
    )
    assert await database.count_open_reports() == 1
    reports = await database.list_reports()
    assert len(reports) == 1
    assert reports[0]["id"] == report_id
    assert reports[0]["message"] == "Game broke"
    assert reports[0]["username"] == "alice"
    assert reports[0]["category"] == "RuntimeError"
    assert await database.resolve_report(report_id)
    assert not await database.resolve_report(report_id)
    assert await database.count_open_reports() == 0

    broadcast_id = await database.create_broadcast(7, "broadcast", "hello", 1)
    await database.finish_broadcast(broadcast_id, "completed", total=1, sent=1, blocked=0, failed=0)
    row = await (
        await database.conn.execute("SELECT * FROM broadcasts WHERE id=?", (broadcast_id,))
    ).fetchone()
    assert (row["status"], row["sent"], row["blocked"], row["failed"]) == (
        "completed",
        1,
        0,
        0,
    )

    running_id = await database.create_broadcast(7, "maintenance", "down", 1)
    await database.set_state("maintenance_announced", "1")
    assert await database.get_state("maintenance_announced") == "1"
    await database.close()
    await database.connect()
    row = await (
        await database.conn.execute("SELECT * FROM broadcasts WHERE id=?", (running_id,))
    ).fetchone()
    assert row["status"] == "interrupted"
    assert row["finished_at"] is not None


async def test_broadcast_delivery_counts_blocked_retries_and_failures(database):
    for user_id in (1, 2, 3, 4):
        await database.upsert_user(user_id)

    attempts: dict[int, int] = {}
    delivered: list[int] = []

    class FakeBot:
        async def send_message(
            self, *, chat_id: int, text: str, parse_mode: str | None = None
        ) -> None:
            attempts[chat_id] = attempts.get(chat_id, 0) + 1
            if chat_id == 2:
                raise Forbidden("blocked")
            if chat_id == 3 and attempts[chat_id] == 1:
                raise RetryAfter(0)
            if chat_id == 4:
                raise RuntimeError("network")
            delivered.append(chat_id)

    result = await deliver_broadcast(
        FakeBot(), database, admin_id=99, message="hello", kind="broadcast"
    )
    assert result.total == 4
    assert result.sent == 2
    assert result.blocked == 1
    assert result.failed == 1
    assert result.status == "completed"
    assert delivered == [1, 3]
    assert attempts[3] == 2
    row = await (
        await database.conn.execute("SELECT * FROM broadcasts WHERE id=?", (result.broadcast_id,))
    ).fetchone()
    assert (row["sent"], row["blocked"], row["failed"], row["total"]) == (2, 1, 1, 4)


async def test_cancelled_broadcast_is_marked_interrupted(database):
    await database.upsert_user(1)
    await database.upsert_user(2)
    started = asyncio.Event()
    release = asyncio.Event()

    class SlowBot:
        async def send_message(
            self, *, chat_id: int, text: str, parse_mode: str | None = None
        ) -> None:
            started.set()
            await release.wait()

    task = asyncio.create_task(
        deliver_broadcast(SlowBot(), database, admin_id=9, message="wait", kind="broadcast")
    )
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    row = await (
        await database.conn.execute("SELECT * FROM broadcasts ORDER BY id DESC LIMIT 1")
    ).fetchone()
    assert row["status"] == "interrupted"
    assert row["finished_at"] is not None


async def test_startup_announces_back_online_after_maintenance(settings):
    app = build_app(settings)
    database = app.bot_data["db"]
    await database.connect()
    try:
        await database.upsert_user(1, first_name="Player")
        await database.set_state("maintenance_announced", "1")
        bot = SimpleNamespace(
            get_me=AsyncMock(return_value=SimpleNamespace(username="fixture")),
            set_my_commands=AsyncMock(),
            send_message=AsyncMock(),
        )
        app.bot = bot
        await _post_init(app)
        tasks = list(app.bot_data.get("background_tasks", set()))
        if tasks:
            await asyncio.gather(*tasks)
        bot.send_message.assert_awaited_once_with(
            chat_id=1, text="Akinator bot is back online. Use /play to start a new game."
        )
        assert await database.get_state("maintenance_announced") == "0"
    finally:
        await _post_shutdown(app)


async def test_report_and_admin_broadcast_flow_through_handlers(settings, monkeypatch):
    calls: list[tuple[str, dict]] = []
    message_counter = 1000

    async def telegram(self, url, method, request_data=None, **kwargs):
        nonlocal message_counter
        endpoint = url.rsplit("/", 1)[-1]
        params = dict(request_data.parameters) if request_data else {}
        calls.append((endpoint, params))
        if endpoint == "getMe":
            result = {"id": 100, "is_bot": True, "first_name": "Test", "username": "test_bot"}
        elif endpoint == "sendMessage":
            message_counter += 1
            result = {
                "message_id": message_counter,
                "date": 1,
                "chat": {"id": int(params.get("chat_id", 1)), "type": "private"},
                "text": params.get("text", ""),
            }
        else:
            result = True
        return 200, json.dumps({"ok": True, "result": result}).encode()

    monkeypatch.setattr(HTTPXRequest, "do_request", telegram)

    def message_update(
        update_id: int,
        user_id: int,
        text: str,
        *,
        message_id: int | None = None,
    ) -> Update:
        message = {
            "message_id": message_id or update_id,
            "date": int(datetime.now(UTC).timestamp()),
            "chat": {"id": user_id, "type": "private"},
            "from": {"id": user_id, "is_bot": False, "first_name": f"User{user_id}"},
            "text": text,
        }
        if text.startswith("/"):
            command = text.split(maxsplit=1)[0]
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(command)}]
        return Update.de_json({"update_id": update_id, "message": message}, app.bot)

    def callback_update(update_id: int, user_id: int, message_id: int, data: str) -> Update:
        callback = {
            "id": f"cb{update_id}",
            "from": {
                "id": user_id,
                "is_bot": False,
                "first_name": f"User{user_id}",
            },
            "chat_instance": "chat",
            "message": {
                "message_id": message_id,
                "date": 1,
                "chat": {"id": user_id, "type": "private"},
                "text": "panel",
            },
            "data": data,
        }
        return Update.de_json({"update_id": update_id, "callback_query": callback}, app.bot)

    app = build_app(settings)
    await app.initialize()
    await _post_init(app)
    await app.start()
    try:
        database = app.bot_data["db"]
        await database.upsert_user(1, first_name="Admin")
        await database.upsert_user(2, first_name="Player")

        await app.process_update(message_update(1, 2, "/report"))
        await app.process_update(message_update(2, 2, "it broke on question 3"))
        reports = await database.list_reports()
        assert len(reports) == 1
        assert reports[0]["message"] == "it broke on question 3"
        assert reports[0]["user_id"] == 2

        broadcast_text = "<b>Latest changes are live!</b>\n\n• Feature one"
        await app.process_update(message_update(3, 1, f"/broadcast {broadcast_text}"))
        previews = [
            params
            for endpoint, params in calls
            if endpoint == "sendMessage" and "Preview" in str(params.get("text", ""))
        ]
        assert previews
        assert "• Feature one" in previews[-1]["text"]
        assert "\n\n" in previews[-1]["text"]
        assert previews[-1].get("parse_mode") == "HTML"
        markup = previews[-1]["reply_markup"]
        if isinstance(markup, str):
            markup = json.loads(markup)
        token_data = markup["inline_keyboard"][0][0]["callback_data"]
        assert token_data.startswith("adm:bcs:")
        await app.process_update(callback_update(5, 1, message_counter, token_data))

        tasks = list(app.bot_data.get("background_tasks", set()))
        if tasks:
            await asyncio.gather(*tasks)
        sent_messages = [
            (int(params["chat_id"]), params.get("text"), params.get("parse_mode"))
            for endpoint, params in calls
            if endpoint == "sendMessage" and "chat_id" in params
        ]
        assert (1, broadcast_text, "HTML") in sent_messages
        assert (2, broadcast_text, "HTML") in sent_messages
        # Non-admins cannot broadcast or see admin-only flows.
        row = await (
            await database.conn.execute("SELECT * FROM broadcasts ORDER BY id DESC LIMIT 1")
        ).fetchone()
        assert (row["kind"], row["status"], row["total"], row["sent"]) == (
            "broadcast",
            "completed",
            2,
            2,
        )

        await app.process_update(message_update(6, 2, "/broadcast nope"))
        assert "Unknown command" in str(calls[-1][1].get("text", ""))
        await app.process_update(message_update(7, 1, "/maintenance Bot going offline"))
        maintenance_previews = [
            params
            for endpoint, params in calls
            if endpoint == "sendMessage"
            and "Maintenance notice preview" in str(params.get("text", ""))
        ]
        assert maintenance_previews
        markup = maintenance_previews[-1]["reply_markup"]
        if isinstance(markup, str):
            markup = json.loads(markup)
        token_data = markup["inline_keyboard"][0][0]["callback_data"]
        assert token_data.startswith("adm:bcs:")
        await app.process_update(callback_update(8, 1, message_counter, token_data))
        tasks = list(app.bot_data.get("background_tasks", set()))
        if tasks:
            await asyncio.gather(*tasks)
        assert await database.get_state("maintenance_announced") == "1"
        row = await (
            await database.conn.execute("SELECT * FROM broadcasts ORDER BY id DESC LIMIT 1")
        ).fetchone()
        assert (row["kind"], row["status"]) == ("maintenance", "completed")

        await app.process_update(callback_update(9, 1, message_counter, "adm:ov"))
        assert any(
            endpoint == "editMessageText"
            and "Bot status" in str(params.get("text", ""))
            and "Community" in str(params.get("text", ""))
            and "API calls" in str(params.get("text", ""))
            for endpoint, params in calls
        )
        await app.process_update(callback_update(20, 1, message_counter, "adm:api:all"))
        assert any(
            endpoint == "editMessageText" and "API statistics" in str(params.get("text", ""))
            for endpoint, params in calls
        )

        reports = await database.list_reports(status="open")
        report_id = reports[0]["id"]
        await app.process_update(callback_update(10, 1, message_counter, f"adm:rpl:{report_id}"))
        await app.process_update(message_update(11, 1, "Fixed in v3.2.0"))
        resolved = await database.list_reports(status="resolved")
        assert resolved and resolved[0]["admin_reply"] == "Fixed in v3.2.0"
        assert any(
            endpoint == "sendMessage"
            and int(params.get("chat_id", 0)) == 2
            and "Admin replied" in str(params.get("text", ""))
            for endpoint, params in calls
        )

        await app.process_update(callback_update(12, 1, message_counter, "adm:find"))
        await app.process_update(message_update(13, 1, "2"))
        details = [
            params
            for endpoint, params in calls
            if endpoint == "sendMessage" and "User details" in str(params.get("text", ""))
        ]
        assert details
        detail_markup = details[-1]["reply_markup"]
        if isinstance(detail_markup, str):
            detail_markup = json.loads(detail_markup)
        ban_data = detail_markup["inline_keyboard"][0][0]["callback_data"]
        assert ban_data == "adm:ban:2"
        await app.process_update(callback_update(14, 1, message_counter, ban_data))
        assert (await database.get_user(2)).is_banned
        await app.process_update(callback_update(15, 1, message_counter, "adm:unban:2"))
        assert not (await database.get_user(2)).is_banned

        await app.process_update(message_update(16, 1, "/broadcast target test"))
        target_previews = [
            params
            for endpoint, params in calls
            if endpoint == "sendMessage" and "Preview" in str(params.get("text", ""))
        ]
        markup = target_previews[-1]["reply_markup"]
        if isinstance(markup, str):
            markup = json.loads(markup)
        active_data = markup["inline_keyboard"][1][1]["callback_data"]
        await app.process_update(callback_update(17, 1, message_counter, active_data))
        edited = [
            params
            for endpoint, params in calls
            if endpoint == "editMessageText"
            and "Active in last 7 days" in str(params.get("text", ""))
        ]
        assert edited
        edited_markup = edited[-1]["reply_markup"]
        if isinstance(edited_markup, str):
            edited_markup = json.loads(edited_markup)
        schedule_data = edited_markup["inline_keyboard"][2][0]["callback_data"]
        assert schedule_data.startswith("adm:bsc:")
        await app.process_update(callback_update(18, 1, message_counter, schedule_data))
        await app.process_update(message_update(19, 1, "1h"))
        assert await database.count_pending_scheduled() == 1
    finally:
        await app.stop()
        await _post_shutdown(app)
