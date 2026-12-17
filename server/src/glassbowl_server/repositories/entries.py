"""One event's entry list. Only services build this, after authorising the caller for the event."""

import json
import uuid
from collections.abc import Collection
from datetime import datetime
from typing import NamedTuple

from sqlalchemy import ColumnElement, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.entries.parsing import ParsedEntry
from glassbowl_server.models import Entry, Event


class ReplayRow(NamedTuple):
    """What replaying draws and labelling winners need of an entry, without the private columns."""

    public_id: str
    private_hash: str
    label: str | None


_COPY_COLUMNS = (
    "event_id",
    "position",
    "public_id",
    "label",
    "private",
    "private_hash",
    "source_row",
)


class EntryRepository:
    def __init__(self, session: AsyncSession, event_id: uuid.UUID) -> None:
        self.session = session
        self.event_id = event_id

    async def lock_event(self) -> Event:
        """The event row, locked FOR NO KEY UPDATE until the transaction ends: imports, the freeze
        and audit appends for this event then happen one at a time."""
        query = (
            select(Event)
            .where(Event.id == self.event_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)  # as locked, not as loaded before
        )
        return (await self.session.scalars(query)).one()

    async def replace(self, entries: list[ParsedEntry], private_hashes: list[str]) -> None:
        """Store ``entries`` in order, with each one's ``private_columns_hash``.

        With COPY rather than INSERT: for 20,000 rows an ORM insert spends most of a second
        building parameters on the event loop, and several more on the round trips."""
        await self.session.execute(delete(Entry).where(Entry.event_id == self.event_id))
        # New private columns: the retention sweep deletes them in their turn.
        await self.session.execute(
            update(Event).where(Event.id == self.event_id).values(private_deleted_at=None)
        )
        if not entries:
            return
        records = [
            (
                self.event_id,
                position,
                entry.public_id,
                entry.label,
                json.dumps(
                    entry.private, ensure_ascii=False
                ),  # the dialect's JSONB codec takes text
                private_hash,
                entry.source_row,
            )
            for position, (entry, private_hash) in enumerate(
                zip(entries, private_hashes, strict=True)
            )
        ]
        raw = await (await self.session.connection()).get_raw_connection()
        asyncpg_connection = raw.driver_connection  # in this session's transaction
        assert asyncpg_connection is not None
        await asyncpg_connection.copy_records_to_table(
            Entry.__tablename__, records=records, columns=_COPY_COLUMNS
        )

    def _matching(self, search: str | None) -> list[ColumnElement[bool]]:
        """This event's entries, or those whose ID or label contains ``search`` (any case)."""
        conditions: list[ColumnElement[bool]] = [Entry.event_id == self.event_id]
        if search:
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            conditions.append(
                or_(
                    Entry.public_id.ilike(pattern, escape="\\"),
                    Entry.label.ilike(pattern, escape="\\"),
                )
            )
        return conditions

    async def count(self, search: str | None = None) -> int:
        query = select(func.count()).select_from(Entry).where(*self._matching(search))
        return (await self.session.scalar(query)) or 0

    async def page(self, offset: int, limit: int, search: str | None = None) -> list[Entry]:
        query = (
            select(Entry)
            .where(*self._matching(search))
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

    async def labels(self, public_ids: Collection[str]) -> dict[str, str]:
        """Display labels of these entries (their ID where there's no label)."""
        if not public_ids:
            return {}
        query = select(Entry.public_id, Entry.label).where(
            Entry.event_id == self.event_id, Entry.public_id.in_(list(public_ids))
        )
        return {
            public_id: label or public_id for public_id, label in await self.session.execute(query)
        }

    async def freeze(self, at: datetime, pool_root: bytes, live_until: datetime) -> None:
        values = {"frozen_at": at, "pool_root": pool_root, "live_until": live_until}
        await self.session.execute(update(Event).where(Event.id == self.event_id).values(**values))
