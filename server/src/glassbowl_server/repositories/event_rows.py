"""One event's row, not scoped to an account: locking it and changing its plan.

Callers have already authorised the caller for the event, or act for no account at all (the
payment webhook, the resolver, the retention sweep, the admin command).
"""

import uuid

from sqlalchemy import Select, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.models import Event, Plan


def _locked(event_id: uuid.UUID) -> Select[Event]:
    return (
        select(Event)
        .where(Event.id == event_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)  # as locked, not as loaded before
    )


async def lock_event(session: AsyncSession, event_id: uuid.UUID) -> Event:
    """The event row, locked FOR NO KEY UPDATE until the transaction ends: imports, the freeze,
    draws, plan changes and audit appends for this event then happen one at a time."""
    return (await session.scalars(_locked(event_id))).one()


async def lock_event_if_exists(session: AsyncSession, event_id: uuid.UUID) -> Event | None:
    """The event row, locked as ``lock_event`` locks it, or ``None`` if there is no such event
    (a Polar order's metadata may name any ID). Lock it before anything references it, so a
    freeze and a payment for the same event wait for each other instead of deadlocking."""
    return (await session.scalars(_locked(event_id))).one_or_none()


async def set_plan(
    session: AsyncSession, event_id: uuid.UUID, plan: Plan, entry_limit: int | None
) -> None:
    await session.execute(
        update(Event).where(Event.id == event_id).values(plan=plan, entry_limit=entry_limit)
    )
