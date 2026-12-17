"""What the service operator sees of one event, for the admin commands (``admin.py``).

Unlike ``EventRepository``, this isn't scoped to an account: only the operator's command line
uses it, never a route.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.models import Account, Entry, Event, EventMember, Plan, Role


@dataclass(frozen=True)
class EventOverview:
    id: uuid.UUID
    name: str
    owner: str
    """The owner's email, for the operator to match against the quote."""
    plan: Plan
    entry_limit: int | None
    entries: int
    frozen_at: datetime | None


async def event_overview(session: AsyncSession, event_id: uuid.UUID) -> EventOverview | None:
    entries = select(func.count()).where(Entry.event_id == Event.id).scalar_subquery()
    query = (
        select(Event, Account.email, entries)
        .join(EventMember, (EventMember.event_id == Event.id) & (EventMember.role == Role.OWNER))
        .join(Account, Account.id == EventMember.account_id)
        .where(Event.id == event_id)
    )
    row = (await session.execute(query)).one_or_none()
    if row is None:
        return None
    event, owner, count = row
    return EventOverview(
        event.id, event.name, owner, event.plan, event.entry_limit, int(count), event.frozen_at
    )
