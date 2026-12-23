"""Game workflows: upstream effects, atomic records, then presentation."""

from __future__ import annotations

import html
import logging
from contextlib import suppress

from telegram.error import TelegramError

from akinator_bot.db import Database, UserRow
from akinator_bot.game import GameService
from akinator_bot.i18n import t
from akinator_bot.keyboards import error_keyboard, play_again_keyboard
from akinator_bot.presentation import Renderer, Screen, game_result, game_screen
from akinator_bot.sessions import (
    BannedError,
    GamePhase,
    GameSession,
    InvitationUsedError,
    SessionManager,
)
from akinator_bot.themes import normalize_theme

logger = logging.getLogger(__name__)


class GameController:
    def __init__(
        self, database: Database, sessions: SessionManager, games: GameService, renderer: Renderer
    ) -> None:
        self.db = database
        self.sessions = sessions
        self.games = games
        self.renderer = renderer
        self.last_errors: dict[int, dict[str, str]] = {}

    async def render(self, bot, session: GameSession) -> None:
        await self.renderer.edit(
            bot, session, game_screen(session, self.renderer.settings.assets_dir)
        )
        session.shown_revision = session.revision

    async def _close(self, session: GameSession, outcome: str) -> None:
        try:
            await self.db.finish_game(session.session_id, outcome)
        finally:
            await self.sessions.remove(session.session_id, locked=True)

    async def _error(self, bot, session: GameSession, exc: Exception) -> None:
        message = self.games.map_error(exc, session.ui_lang)
        self.games.record_error(exc)
        if len(self.last_errors) >= 500:
            self.last_errors.pop(next(iter(self.last_errors)), None)
        self.last_errors[session.user_id] = {
            "category": type(exc).__name__,
            "message": message,
            "session_id": session.session_id,
        }
        with suppress(Exception):
            await self.db.log_event("game_error", session.user_id, type(exc).__name__)
        if self.games.recoverable(exc) and session.aki is not None:
            screen = game_screen(session, self.renderer.settings.assets_dir)
            await self.renderer.edit(
                bot, session, Screen(message + "\n\n" + screen.text, screen.image, screen.keyboard)
            )
            return
        try:
            await self.renderer.edit(
                bot,
                session,
                Screen(message, keyboard=error_keyboard(session.ui_lang)),
            )
        finally:
            await self._close(session, "failed")

    async def admit(
        self,
        user: UserRow,
        *,
        chat_id: int | None = None,
        message_thread_id: int | None = None,
        inline_message_id: str | None = None,
        challenge_from: int | None = None,
    ) -> GameSession:
        """Reserve this user's one game, or raise AdmissionError with the reason.

        Every rule about who may start a game lives here. Follow it with start().
        """
        if user.is_banned:
            raise BannedError
        # Retire expired entries before deciding admission; never evict live games.
        await self.cleanup()
        session = await self.sessions.create(
            user.user_id,
            language=user.aki_lang,
            child_mode=user.child_mode,
            theme=normalize_theme(user.aki_theme, user.aki_lang),
            ui_lang=user.ui_lang,
            challenge_from=challenge_from,
            chat_id=chat_id,
            message_thread_id=message_thread_id,
            inline_message_id=inline_message_id,
        )
        try:
            if inline_message_id and not await self.db.claim_inline(inline_message_id):
                raise InvitationUsedError
        except BaseException:
            await self.sessions.remove(session.session_id)
            raise
        return session

    async def start(self, bot, session: GameSession) -> None:
        """Show the board of an admitted game, then its first question."""
        async with session.lock:
            if (
                self.sessions.get(session.session_id) is not session
                or session.phase != GamePhase.PENDING
            ):
                return
            session.phase = GamePhase.STARTING
            try:
                await self._open_board(bot, session)
                await self._begin(bot, session)
            except BaseException:
                # Sending may fail even when the remote game started. Retire it
                # rather than leave a live client nobody can reach.
                await self._close(session, "failed")
                raise

    async def _open_board(self, bot, session: GameSession) -> None:
        if session.is_inline:
            await self.renderer.edit(bot, session, Screen(t(session.ui_lang, "STARTING_GAME")))
            return
        message = await self.renderer.send_loading(
            bot, session.chat_id, session.ui_lang, message_thread_id=session.message_thread_id
        )
        session.message_id = message.message_id

    async def _begin(self, bot, session: GameSession) -> None:
        try:
            await self.games.start_akinator(session)
            if not await self.db.start_game(
                session.session_id,
                session.user_id,
                chat_id=session.chat_id,
                challenge_from=session.challenge_from,
                aki_lang=session.language,
                aki_theme=session.theme,
                child_mode=session.child_mode,
            ):
                raise RuntimeError("Game was already started")
        except Exception as exc:
            await self._error(bot, session, exc)
            return
        if session.phase == GamePhase.DONE:
            await self.db.finish_game(session.session_id, self.outcome(session))
            await self._complete(bot, session)
        else:
            await self.render(bot, session)

    @staticmethod
    def outcome(session: GameSession) -> str:
        aki = session.aki
        if aki.child_mode_blocked:
            return "blocked"
        if aki.soundlike:
            return "soundlike"
        return "correct" if aki.win else "wrong"

    async def _complete(self, bot, session: GameSession) -> None:
        outcome = self.outcome(session)
        try:
            await self.render(bot, session)
            if session.challenge_from and bot is not None:
                await self._notify_challenge(bot, session, outcome)
        finally:
            await self.sessions.remove(session.session_id, locked=True)

    async def _notify_challenge(self, bot, session: GameSession, outcome: str) -> None:
        creator_id = session.challenge_from
        if creator_id in (None, session.user_id) or outcome not in {"correct", "wrong"}:
            return
        try:
            creator = await self.db.get_user(creator_id)
            player = await self.db.get_user(session.user_id)
            if creator is None or player is None:
                return
            last = await self.db.get_last_finished_game(creator_id) or {}
            scores = (
                (player, outcome, session.questions),
                (creator, last.get("status", ""), last.get("questions")),
            )
            for reader in (creator, player):
                lines = [
                    f"<b>{html.escape(user.display_name)}</b>: "
                    f"{game_result(reader.ui_lang, status, questions) or '—'}"
                    for user, status, questions in scores
                ]
                title = f"<b>{t(reader.ui_lang, 'CHALLENGE_RESULT_TITLE')}</b>"
                with suppress(TelegramError):  # Either of them may have blocked the bot.
                    await bot.send_message(
                        chat_id=reader.user_id,
                        text="\n".join([title, "", *lines]),
                        parse_mode="HTML",
                    )
        except Exception:
            logger.warning("Challenge notification failed for session=%s", session.session_id)

    async def action(
        self, bot, session: GameSession, revision: int, choice: str, *, confirm: bool = False
    ) -> bool:
        async with session.lock:
            if self.sessions.get(session.session_id) is not session or session.aki is None:
                return False
            expected_phase = GamePhase.PROPOSITION if confirm else GamePhase.PLAYING
            if revision != session.revision or session.phase != expected_phase:
                # A previous action may have succeeded while its Telegram edit
                # failed. Re-render its latest revision without sending again.
                if session.shown_revision != session.revision:
                    await self.render(bot, session)
                return False
            try:
                if confirm:
                    if choice not in {"y", "n"}:
                        return False
                    await self.games.confirm_win(session, yes=choice == "y")
                    delta = 0
                else:
                    await self.games.answer(session, choice)
                    delta = -1 if choice == "b" and session.questions else 0 if choice == "b" else 1
                outcome = self.outcome(session) if session.phase == GamePhase.DONE else None
                if not await self.db.record_action(
                    session.session_id,
                    revision,
                    delta,
                    session.phase.value,
                    outcome,
                    guess=session.aki.name_proposition if outcome == "correct" else None,
                ):
                    raise RuntimeError("Game revision could not be committed")
                session.revision += 1
                session.questions += delta
            except Exception as exc:
                await self._error(bot, session, exc)
                return False
            if session.phase == GamePhase.DONE:
                await self._complete(bot, session)
            else:
                await self.render(bot, session)
            return True

    async def resume(
        self, bot, session: GameSession, chat_id: int, message_thread_id: int | None = None
    ) -> None:
        """Move a live game to a new message at the bottom of the chat."""
        async with session.lock:
            if self.sessions.get(session.session_id) is not session or session.aki is None:
                return
            old = (session.inline_message_id, session.chat_id, session.message_id)
            message = await self.renderer.send_loading(
                bot, chat_id, session.ui_lang, message_thread_id=message_thread_id
            )
            session.inline_message_id = None
            session.chat_id, session.message_id = chat_id, message.message_id
            session.touch()
            try:
                await self.render(bot, session)
            except BaseException:
                # Keep the old board playable instead of an empty new message.
                session.inline_message_id, session.chat_id, session.message_id = old
                with suppress(TelegramError):
                    await bot.delete_message(chat_id, message.message_id)
                raise
            inline_message_id, old_chat_id, old_message_id = old
            with suppress(TelegramError):  # The old message may be gone already.
                if inline_message_id:
                    await bot.edit_message_reply_markup(inline_message_id=inline_message_id)
                else:
                    await bot.edit_message_reply_markup(old_chat_id, old_message_id)

    async def cancel(self, bot, session: GameSession) -> None:
        async with session.lock:
            if self.sessions.get(session.session_id) is not session:
                return
            try:
                await self.db.finish_game(session.session_id, "cancelled")
                try:
                    await self.renderer.edit(
                        bot,
                        session,
                        Screen(
                            t(session.ui_lang, "CANCEL_CAPTION"),
                            self.renderer.settings.assets_dir / "aki_defeat.png",
                            play_again_keyboard(session.ui_lang),
                        ),
                    )
                except TelegramError as exc:
                    # The player may have deleted the game message.
                    logger.warning("Could not show cancellation: %s", type(exc).__name__)
            finally:
                await self.sessions.remove(session.session_id, locked=True)

    async def cleanup(self) -> None:
        for session in await self.sessions.cleanup_expired():
            await self.db.finish_game(session.session_id, "expired")
