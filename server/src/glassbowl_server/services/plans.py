"""Changing an event's plan: for the payment webhook (#35), never for organisers, so no route
reaches it. Custom plans have no way in until their design (#50) lands."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_draw.canonical import CanonicalValue
from glassbowl_server.clock import Clock
from glassbowl_server.errors import ConflictError, InvalidInputError
from glassbowl_server.models import Event, Plan
from glassbowl_server.repositories.audit import AuditRepository
from glassbowl_server.repositories.event_rows import lock_event, set_plan
from glassbowl_server.rules import plans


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

    async def switch(
        self,
        event_id: uuid.UUID,
        plan: Plan,
        entry_limit: int | None = None,
    ) -> Event:
        """``change`` without the commit, for a caller with more to do in the same transaction.
        Locks the event row and logs ``plan.changed``; a change to the same plan logs nothing."""
        try:
            plans.limits_of(plan, entry_limit)
        except ValueError as error:
            raise InvalidInputError(str(error)) from error
        if plan != Plan.CUSTOM and entry_limit is not None:
            raise InvalidInputError("only a custom plan has its own entry limit")
        event = await lock_event(self.session, event_id)
        if event.frozen_at is not None:
            raise ConflictError("the entry list is frozen: the event's plan can't change any more")
        if (event.plan, event.entry_limit) == (plan, entry_limit):
            return event
        await set_plan(self.session, event_id, plan, entry_limit)
        payload: dict[str, CanonicalValue] = {"plan": plan.value}
        if entry_limit is not None:
            payload["entryLimit"] = entry_limit
        await AuditRepository(self.session, event_id).append("plan.changed", payload, self.clock())
        return event
