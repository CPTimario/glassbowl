"""The retention sweep: deleting private columns once they fall due (see ``retention.py``).

It also deletes sign-in links and sessions that can no longer be used. It runs inside the server,
but never on a timer of its own: Neon's free compute sleeps only after
five minutes without queries, and an hourly query would keep it awake for good. Instead a request
that opens a database session pokes it (``db.get_session``), and it runs at most once every
``GB_RETENTION_SWEEP_EVERY``. While nobody uses the app, nothing runs; deletion then waits for the
next request, which comes with the next sign-in, audit page or draw.
"""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from glassbowl_server.clock import Clock
from glassbowl_server.models import Event
from glassbowl_server.repositories.accounts import SessionRepository, SignInTokenRepository
from glassbowl_server.repositories.event_rows import lock_event
from glassbowl_server.repositories.retention import RetentionRepository
from glassbowl_server.rules.retention import deletion_due

logger = logging.getLogger(__name__)


class RetentionSweep:
    def __init__(
        self, sessionmaker: async_sessionmaker[AsyncSession], clock: Clock, every: timedelta
    ) -> None:
        self.sessionmaker = sessionmaker
        self.clock = clock
        self.every = every
        self._last_started: datetime | None = None
        self._task: asyncio.Task[int] | None = None

    def poke(self) -> None:
        """The app is in use: sweep in the background unless a sweep ran in the last ``every``
        or is still running."""
        now = self.clock()
        if self._task is not None and not self._task.done():
            return
        if self._last_started is not None and now - self._last_started < self.every:
            return
        self._last_started = now
        self._task = asyncio.create_task(self._sweep_logged())

    async def stop(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _sweep_logged(self) -> int:
        try:
            return await self.sweep()
        except Exception:
            logger.exception("the retention sweep failed; it runs again on a later request")
            return 0

    @property
    def last_started(self) -> datetime | None:
        """When the last sweep started, if one has."""
        return self._last_started

    async def sweep(self) -> int:
        """Delete the private columns of every event they're due for, and sign-in links and
        sessions no longer usable. Returns how many events. One event failing (a time zone tzdata
        no longer knows, say) doesn't hold up the rest."""
        now = self.clock()
        try:
            await self.purge_sign_ins(now)
        except Exception:
            logger.exception("purging old sign-in links and sessions failed")
        deleted = 0
        for event_id in await self.due(now):
            try:
                deleted += await self._delete(event_id, now)
            except Exception:
                logger.exception("deleting the private columns of event %s failed", event_id)
        return deleted

    async def purge_sign_ins(self, now: datetime) -> tuple[int, int]:
        """Delete sign-in links used or expired, and expired sessions: none can sign anyone in.
        Returns how many of each. (The per-inbox limit on links is kept in memory, not here.)"""
        async with self.sessionmaker() as session:
            links = await SignInTokenRepository(session).purge(now)
            sessions = await SessionRepository(session).purge(now)
            await session.commit()
        if links or sessions:
            logger.info("deleted %s old sign-in links and %s expired sessions", links, sessions)
        return links, sessions

    async def due(self, now: datetime) -> list[uuid.UUID]:
        """The events whose private columns are due for deletion at ``now``."""
        async with self.sessionmaker() as session:
            candidates = await RetentionRepository(session).candidates()
        return [event.id for event, last in candidates if _is_due_logged(event, last, now)]

    async def _delete(self, event_id: uuid.UUID, now: datetime) -> int:
        async with self.sessionmaker() as session:
            # Under the event's lock, and checked again: an import, a draw or a new date may
            # have come in since the list was read.
            await lock_event(session, event_id)
            repository = RetentionRepository(session)
            current = await repository.candidates(event_id)
            if not current or not _is_due(*current[0], now):
                return 0
            entries = await repository.delete_private(event_id, now)
            await session.commit()
        logger.info("deleted the private columns of %s entries of event %s", entries, event_id)
        return 1


def _is_due_logged(event: Event, last_record: datetime | None, now: datetime) -> bool:
    try:
        return _is_due(event, last_record, now)
    except Exception:
        logger.exception("can't tell when event %s's private columns are due", event.id)
        return False


def _is_due(event: Event, last_record: datetime | None, now: datetime) -> bool:
    due = deletion_due(event, last_record)
    return due is not None and due <= now
