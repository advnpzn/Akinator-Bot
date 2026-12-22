"""Akinator adapter with bounded admission and explicit state transitions."""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import akipy
import httpx
from akipy.async_akinator import Akinator

from akinator_bot import i18n
from akinator_bot.sessions import GamePhase, GameSession

if TYPE_CHECKING:
    from akinator_bot.config import Settings
    from akinator_bot.db import Database

logger = logging.getLogger(__name__)


class UpstreamBusy(RuntimeError):
    """No upstream slot was available; the action has not been sent."""


class GameService:
    def __init__(self, settings: Settings, database: Database | None = None) -> None:
        self.settings = settings
        self.database = database
        self._sem = asyncio.Semaphore(settings.max_concurrent_aki_calls)
        # Loading the certificate store blocks the event loop, so do it once.
        self._ssl = httpx.create_ssl_context()
        self.started_at = datetime.now(UTC)
        self.last_success_at: str | None = None
        self.last_error_at: str | None = None
        self.last_error_type: str | None = None
        self.success_count = 0
        self.error_count = 0

    async def _record_api(
        self,
        kind: str,
        *,
        ok: bool,
        started: float,
        error_type: str = "",
        user_id: int | None = None,
    ) -> None:
        if self.database is None:
            return
        latency_ms = max(0, int((time.perf_counter() - started) * 1000))
        day = datetime.now(UTC).date().isoformat()
        try:
            await self.database.record_api_call(
                day,
                kind,
                ok,
                latency_ms,
                error_type=error_type,
                user_id=user_id,
            )
        except Exception as exc:
            logger.warning("Could not record API metric: %s", type(exc).__name__)

    def record_success(self) -> None:
        self.last_success_at = datetime.now(UTC).replace(microsecond=0).isoformat()
        self.success_count += 1

    def record_error(self, exc: BaseException) -> None:
        self.last_error_at = datetime.now(UTC).replace(microsecond=0).isoformat()
        self.last_error_type = type(exc).__name__
        self.error_count += 1

    @asynccontextmanager
    async def slot(self):
        try:
            async with asyncio.timeout(self.settings.admission_timeout_seconds):
                await self._sem.acquire()
        except TimeoutError as exc:
            raise UpstreamBusy("The bot is busy. Please try again shortly.") from exc
        try:
            async with asyncio.timeout(self.settings.action_timeout_seconds):
                yield
        finally:
            self._sem.release()

    @staticmethod
    def transition(session: GameSession) -> None:
        aki = session.aki
        if aki is None:
            raise RuntimeError("No active game")
        session.phase = (
            GamePhase.DONE
            if aki.finished
            else GamePhase.PROPOSITION
            if aki.win
            else GamePhase.PLAYING
        )
        session.touch()

    async def start_akinator(self, session: GameSession) -> Akinator:
        async with self.slot():
            aki = Akinator(
                solver_url=self.settings.solver_url,
                solver_timeout=self.settings.solver_timeout_ms,
            )
            # Cookies/clearance remain isolated per game. Each client needs only
            # one active connection, not httpx's default pool of 100.
            aki.client = httpx.AsyncClient(
                verify=self._ssl,
                timeout=30,
                limits=httpx.Limits(max_connections=2, max_keepalive_connections=1),
            )
            session.aki = aki
            started = time.perf_counter()
            try:
                await aki.start_game(
                    language=session.language,
                    child_mode=session.child_mode,
                    game_mode=session.theme,
                )
            except BaseException as exc:
                await self._record_api(
                    "start",
                    ok=False,
                    started=started,
                    error_type=type(exc).__name__,
                    user_id=session.user_id,
                )
                await aki.close()
                session.aki = None
                raise
            else:
                await self._record_api(
                    "start",
                    ok=True,
                    started=started,
                    user_id=session.user_id,
                )
        self.transition(session)
        self.record_success()
        return aki

    async def answer(self, session: GameSession, choice: str) -> Akinator:
        if choice not in {"0", "1", "2", "3", "4", "b"}:
            raise akipy.InvalidChoiceError("Invalid answer")
        aki = session.aki
        if aki is None:
            raise RuntimeError("No active game")
        kind = "back" if choice == "b" else "answer"
        async with self.slot():
            started = time.perf_counter()
            try:
                if choice == "b":
                    await aki.back()
                else:
                    await aki.answer(choice)
            except BaseException as exc:
                await self._record_api(
                    kind,
                    ok=False,
                    started=started,
                    error_type=type(exc).__name__,
                    user_id=session.user_id,
                )
                raise
            else:
                await self._record_api(
                    kind,
                    ok=True,
                    started=started,
                    user_id=session.user_id,
                )
        self.transition(session)
        self.record_success()
        return aki

    async def confirm_win(self, session: GameSession, yes: bool) -> Akinator:
        aki = session.aki
        if aki is None:
            raise RuntimeError("No active game")
        kind = "choose" if yes else "exclude"
        async with self.slot():
            started = time.perf_counter()
            try:
                if yes:
                    await aki.choose()
                else:
                    await aki.exclude()
            except BaseException as exc:
                await self._record_api(
                    kind,
                    ok=False,
                    started=started,
                    error_type=type(exc).__name__,
                    user_id=session.user_id,
                )
                raise
            else:
                await self._record_api(
                    kind,
                    ok=True,
                    started=started,
                    user_id=session.user_id,
                )
        self.transition(session)
        self.record_success()
        return aki

    @staticmethod
    def recoverable(exc: Exception) -> bool:
        # Transport failures may have changed the upstream state. Never replay
        # an uncertain answer. These errors occur before accepting an action.
        return isinstance(exc, (UpstreamBusy, akipy.CantGoBackAnyFurther, akipy.InvalidChoiceError))

    @staticmethod
    def map_error(exc: BaseException, lang: str | None = "en") -> str:
        if isinstance(exc, UpstreamBusy):
            return i18n.t(lang, "ERR_UPSTREAM_BUSY")
        if isinstance(exc, akipy.CantGoBackAnyFurther):
            return i18n.t(lang, "ERR_BACK")
        if isinstance(exc, akipy.InvalidChoiceError):
            return i18n.t(lang, "ERR_INVALID")
        if isinstance(exc, akipy.CloudflareBlockedError):
            return i18n.t(lang, "ERR_BLOCKED")
        if isinstance(exc, akipy.SolverError):
            return i18n.t(lang, "ERR_SOLVER")
        if isinstance(exc, (akipy.AkinatorServerError, TimeoutError)):
            return i18n.t(lang, "ERR_EXPIRED")
        logger.warning("Game request failed: %s", type(exc).__name__)
        return i18n.t(lang, "ERR_GENERIC")
