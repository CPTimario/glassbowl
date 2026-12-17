"""Changing an event's plan: for the payment webhook (#35) and the service operator's grant
(#50, ``admin.py``), never for organisers, so no route reaches it."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_draw.canonical import CanonicalValue
from glassbowl_server.clock import Clock
from glassbowl_server.errors import ConflictError, InvalidInputError
from glassbowl_server.models import Event, Plan
from glassbowl_server.repositories.audit import AuditRepository
from glassbowl_server.repositories.entries import EntryRepository
from glassbowl_server.repositories.event_rows import lock_event, set_plan
from glassbowl_server.rules import plans


def order_reference(reference: str) -> str:
    """What a custom plan's payment is logged as: the ID of the Polar order that paid the quote
    (a UUID), never billing details. Spelled the one way Polar spells it, so the same order
    always reads the same in the log."""
    try:
        return str(uuid.UUID(reference))
    except ValueError as error:
        raise InvalidInputError(
            "the reference must be the Polar order ID the quote was paid with (a UUID)"
        ) from error


class PlanService:
    def __init__(self, session: AsyncSession, clock: Clock) -> None:
        self.session = session
        self.clock = clock

    async def change(
        self, event_id: uuid.UUID, plan: Plan, entry_limit: int | None = None
    ) -> Event:
        """Put the event on ``plan`` (a custom plan with its ``entry_limit``), log it and commit.
        Only before the list is frozen: after that the plan is bound to the event."""
        event = await self.switch(event_id, plan, entry_limit)
        await self.session.commit()
        await self.session.refresh(event)
        return event

    async def grant(self, event_id: uuid.UUID, entry_limit: int, reference: str) -> Event:
        """Put the event on a custom plan of ``entry_limit`` entries, paid by the Polar order
        ``reference``, log ``plan.granted`` and commit. Like a pass, only before the list is
        frozen; granting again changes the limit."""
        reference = order_reference(reference)
        if entry_limit <= plans.PASS_ENTRIES:
            raise InvalidInputError(
                f"a custom plan is for more than the Event Pass's {plans.PASS_ENTRIES:,} entries"
            )
        entries = await EntryRepository(self.session, event_id).count()
        if entry_limit < entries:
            raise InvalidInputError(
                f"the list already has {entries:,} entries: the limit can't be below that"
            )
        event = await self.switch(
            event_id, Plan.CUSTOM, entry_limit, record="plan.granted", reference=reference
        )
        await self.session.commit()
        await self.session.refresh(event)
        return event

    async def switch(
        self,
        event_id: uuid.UUID,
        plan: Plan,
        entry_limit: int | None = None,
        *,
        record: str = "plan.changed",
        reference: str | None = None,
    ) -> Event:
        """``change`` without the commit, for a caller with more to do in the same transaction.
        Locks the event row. Logs ``record``, with ``reference`` when given; a change to the
        same plan logs nothing, unless it carries a reference (a payment to record)."""
        try:
            plans.limits_of(plan, entry_limit)
        except ValueError as error:
            raise InvalidInputError(str(error)) from error
        if plan != Plan.CUSTOM and entry_limit is not None:
            raise InvalidInputError("only a custom plan has its own entry limit")
        event = await lock_event(self.session, event_id)
        if event.frozen_at is not None:
            raise ConflictError("the entry list is frozen: the event's plan can't change any more")
        if (event.plan, event.entry_limit) == (plan, entry_limit) and reference is None:
            return event
        await set_plan(self.session, event_id, plan, entry_limit)
        payload: dict[str, CanonicalValue] = {"plan": plan.value}
        if entry_limit is not None:
            payload["entryLimit"] = entry_limit
        if reference is not None:
            payload["reference"] = reference
        await AuditRepository(self.session, event_id).append(record, payload, self.clock())
        return event
