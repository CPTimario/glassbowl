"""What the retention sweep reads and changes, across all events. Besides the sweep, only an
owner deleting a list's private columns early (``services/entries.py``) uses ``delete_private``,
for an event it has already been authorised for."""

import uuid
from datetime import datetime

from sqlalchemy import ScalarSelect, null, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.models import AuditEvent, Entry, Event


def last_record_at() -> ScalarSelect[datetime]:
    """The time of the event's last audit record, per event row: one step down the audit log's
    primary key, so it costs the same however long the log grows. Records are appended under the
    event's lock with the clock's time, so the highest ``seq`` is the latest."""
    return (
        select(AuditEvent.at)
        .where(AuditEvent.event_id == Event.id)
        .order_by(AuditEvent.seq.desc())
        .limit(1)
        .scalar_subquery()
    )


class RetentionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def candidates(
        self, event_id: uuid.UUID | None = None
    ) -> list[tuple[Event, datetime | None]]:
        """Events whose private columns haven't been deleted and that could be over (frozen, or
        dated), each with the time of its last audit record. Deleted events drop out."""
        last = last_record_at()
        query = select(Event, last).where(
            Event.private_deleted_at.is_(None),
            or_(Event.frozen_at.is_not(None), Event.date.is_not(None)),
        )
        if event_id is not None:
            query = query.where(Event.id == event_id).execution_options(populate_existing=True)
        return [(event, at) for event, at in await self.session.execute(query)]

    async def delete_private(self, event_id: uuid.UUID, at: datetime) -> int:
        """Clear the event's private columns, keeping IDs and private hashes, and record when.
        Returns how many entries still had any."""
        result = await self.session.execute(
            update(Entry)
            .where(
                Entry.event_id == event_id,
                or_(Entry.private.is_not(None), Entry.label.is_not(None)),
            )
            .values(private=null(), label=None)  # SQL NULL, not JSON null
        )
        await self.session.execute(
            update(Event).where(Event.id == event_id).values(private_deleted_at=at)
        )
        return result.rowcount  # type: ignore[attr-defined, no-any-return]
