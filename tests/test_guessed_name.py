"""The guessed name is stored, listed in /history, and shared."""

from unittest.mock import AsyncMock

from test_regressions import chat  # noqa: F401  (chat is a fixture)

from akinator_bot.handlers.history import render_history_text
from akinator_bot.sessions import GamePhase


async def finish(database, sid, guess, outcome="correct"):
    await database.start_game(sid, 2)
    await database.record_action(sid, 0, 1, "done", outcome, guess=guess)


async def share(chat):  # noqa: F811
    user = {"id": 2, "is_bot": False, "first_name": "Player"}
    await chat._process(inline_query={"id": "q", "from": user, "offset": "", "query": "result"})
    return str(chat.sent("answerInlineQuery")[-1]["results"])


async def test_confirmed_guess_is_stored(game, monkeypatch):
    game.session.phase = GamePhase.PROPOSITION
    game.aki.name_proposition = "Napoleon"

    async def choose(session, yes):
        session.aki.win = session.aki.finished = True
        session.phase = GamePhase.DONE

    monkeypatch.setattr(game.controller.games, "confirm_win", AsyncMock(side_effect=choose))
    assert await game.controller.action(None, game.session, 0, "y", confirm=True)
    assert (await game.db.get_last_finished_game(1))["guess"] == "Napoleon"


async def test_a_rejected_guess_is_not_stored(game, monkeypatch):
    game.session.phase = GamePhase.PROPOSITION
    game.aki.name_proposition = "Napoleon"

    async def exclude(session, yes):
        session.phase = GamePhase.PLAYING

    monkeypatch.setattr(game.controller.games, "confirm_win", AsyncMock(side_effect=exclude))
    assert await game.controller.action(None, game.session, 0, "n", confirm=True)
    assert [row["guess"] for row in await game.db.list_user_games(1)] == [None]


async def test_history_names_the_guess_and_escapes_it(database):
    await database.upsert_user(2, first_name="Player")
    await finish(database, "g1", "Tom & <Jerry>")
    text = await render_history_text(database, 2)
    assert "✅ <b>Tom &amp; &lt;Jerry&gt;</b> · 1 questions" in text


async def test_history_without_a_name_looks_as_before(database):
    await database.upsert_user(2, first_name="Player")
    await finish(database, "old", None)
    await finish(database, "lost", None, "wrong")
    text = await render_history_text(database, 2)
    assert "✅ correct · 1 questions" in text and "❌ wrong · 1 questions" in text


async def test_share_result_shares_the_last_game(chat):  # noqa: F811
    database = chat.app.bot_data["db"]
    await database.upsert_user(2, first_name="Player")
    await finish(database, "g1", "Napoleon")
    card = await share(chat)
    assert "Akinator guessed <b>Napoleon</b>!" in card and "Akinator stats" in card


async def test_share_result_escapes_the_name(chat):  # noqa: F811
    database = chat.app.bot_data["db"]
    await database.upsert_user(2, first_name="Player")
    await finish(database, "g1", "Tom & <Jerry>")
    assert "<b>Tom &amp; &lt;Jerry&gt;</b>" in await share(chat)


async def test_share_result_without_a_name_shares_only_stats(chat):  # noqa: F811
    await chat.app.bot_data["db"].upsert_user(2, first_name="Player")
    await finish(chat.app.bot_data["db"], "g1", None, "wrong")
    card = await share(chat)
    assert "Akinator stats" in card and "Akinator guessed" not in card


async def test_existing_databases_gain_the_column_and_keep_their_games(database):
    await database.upsert_user(2, first_name="Player")
    await finish(database, "g1", None)
    await database.conn.execute("ALTER TABLE games DROP COLUMN guess")
    await database.conn.commit()
    await database.close()
    await database.connect()
    games = await database.list_user_games(2)
    assert [(row["session_id"], row["guess"]) for row in games] == [("g1", None)]
