"""Rounds and pending batches. Only services build these, after authorising the caller."""

import uuid
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.models import PendingBatch, Round


class RoundRepository:
    def __init__(self, session: AsyncSession, event_id: uuid.UUID) -> None:
        self.session = session
        self.event_id = event_id

    async def all(self) -> list[Round]:
        query = select(Round).where(Round.event_id == self.event_id).order_by(Round.number)
        return list(await self.session.scalars(query))

    async def get(self, number: int) -> Round | None:
        return await self.session.get(Round, (self.event_id, number))

    async def next_number(self) -> int:
        query = select(func.coalesce(func.max(Round.number), 0)).where(
            Round.event_id == self.event_id
        )
        return int(await self.session.scalar(query) or 0) + 1

    async def add(self, round_: Round) -> None:
        self.session.add(round_)
        await self.session.flush()


class PendingBatchRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def for_event(self, event_id: uuid.UUID) -> PendingBatch | None:
        return await self.session.get(PendingBatch, event_id)

    async def due(self, now: datetime, limit: int = 50) -> list[PendingBatch]:
        query = (
            select(PendingBatch)
            .where(PendingBatch.due_at <= now)
            .order_by(PendingBatch.due_at)
            .limit(limit)
        )
        return list(await self.session.scalars(query))

    async def next_due(self) -> datetime | None:
        return await self.session.scalar(select(func.min(PendingBatch.due_at)))

    async def add(self, pending: PendingBatch) -> None:
        self.session.add(pending)
        await self.session.flush()

    async def remove(self, event_id: uuid.UUID) -> None:
        await self.session.execute(delete(PendingBatch).where(PendingBatch.event_id == event_id))
