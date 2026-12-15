"""One event's entry list. Only services build this, after authorising the caller for the event."""

import uuid
from datetime import datetime
from typing import NamedTuple

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_draw.merkle import private_columns_hash
from glassbowl_server.entries.parsing import ParsedEntry
from glassbowl_server.models import Entry, Event


class ReplayRow(NamedTuple):
    """What replaying draws and labelling winners need of an entry, without the private columns."""

    public_id: str
    private_hash: str
    label: str | None


class EntryRepository:
    def __init__(self, session: AsyncSession, event_id: uuid.UUID) -> None:
        self.session = session
        self.event_id = event_id

    async def lock_event(self) -> Event:
        """The event row, locked FOR NO KEY UPDATE until the transaction ends: imports, the freeze
        and audit appends for this event then happen one at a time."""
        query = select(Event).where(Event.id == self.event_id).with_for_update(key_share=True)
        return (await self.session.scalars(query)).one()

    async def replace(self, entries: list[ParsedEntry]) -> None:
        await self.session.execute(delete(Entry).where(Entry.event_id == self.event_id))
        if entries:
            await self.session.execute(
                insert(Entry),
                [
                    {
                        "event_id": self.event_id,
                        "position": position,
                        "public_id": entry.public_id,
                        "label": entry.label,
                        "private": entry.private,
                        "private_hash": private_columns_hash(entry.private),
                        "source_row": entry.source_row,
                    }
                    for position, entry in enumerate(entries)
                ],
            )

    async def count(self) -> int:
        query = select(func.count()).select_from(Entry).where(Entry.event_id == self.event_id)
        return (await self.session.scalar(query)) or 0

    async def page(self, offset: int, limit: int) -> list[Entry]:
        query = (
            select(Entry)
            .where(Entry.event_id == self.event_id)
            .order_by(Entry.position)
            .offset(offset)
            .limit(limit)
        )
        return list(await self.session.scalars(query))

    async def all(self) -> list[Entry]:
        query = select(Entry).where(Entry.event_id == self.event_id).order_by(Entry.position)
        return list(await self.session.scalars(query))

    async def for_replay(self) -> list[ReplayRow]:
        query = (
            select(Entry.public_id, Entry.private_hash, Entry.label)
            .where(Entry.event_id == self.event_id)
            .order_by(Entry.position)
        )
        return [ReplayRow(*row) for row in await self.session.execute(query)]

    async def freeze(self, at: datetime, pool_root: bytes) -> None:
        await self.session.execute(
            update(Event).where(Event.id == self.event_id).values(frozen_at=at, pool_root=pool_root)
        )
