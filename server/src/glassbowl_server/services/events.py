"""Events and their members, with the role checks."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.email import EmailMessage, EmailSender
from glassbowl_server.errors import ConflictError, NotFoundError
from glassbowl_server.models import Account, Role
from glassbowl_server.repositories.accounts import AccountRepository
from glassbowl_server.repositories.events import EventRepository, EventView, Member
from glassbowl_server.services.auth import normalise_email
from glassbowl_server.services.permissions import Action, require


class EventService:
    """Everything here acts as ``account``; other tenants' events are simply not found."""

    def __init__(
        self, session: AsyncSession, account: Account, email: EmailSender, app_url: str
    ) -> None:
        self.session = session
        self.account = account
        self.email = email
        self.app_url = app_url
        self.events = EventRepository(session, account.id)
        self.accounts = AccountRepository(session)

    async def authorize(self, event_id: uuid.UUID, action: Action) -> EventView:
        """The event, if the account may do ``action`` on it. 404 if it can't see the event at
        all, 403 if its role doesn't allow the action. Later services start every call here."""
        view = await self.events.get(event_id)
        if view is None:
            raise NotFoundError("no such event")
        require(view.role, action)
        return view

    async def create(self, name: str) -> EventView:
        view = await self.events.create(name)
        await self.session.commit()
        return view

    async def list_mine(self) -> list[EventView]:
        return await self.events.visible()

    async def get(self, event_id: uuid.UUID) -> EventView:
        return await self.authorize(event_id, Action.VIEW)

    async def rename(self, event_id: uuid.UUID, name: str) -> EventView:
        await self.authorize(event_id, Action.EDIT_EVENT)
        await self.events.rename(event_id, name)
        await self.session.commit()
        return await self.authorize(event_id, Action.VIEW)

    async def members(self, event_id: uuid.UUID) -> list[Member]:
        await self.authorize(event_id, Action.VIEW)
        return await self.events.members(event_id)

    async def invite_operator(self, event_id: uuid.UUID, email: str) -> Member:
        view = await self.authorize(event_id, Action.INVITE_OPERATORS)
        email = normalise_email(email)
        invitee = await self.accounts.get_or_create(email)
        if not await self.events.add_member(event_id, invitee.id, Role.OPERATOR):
            raise ConflictError(f"{email} is already on this event")
        await self.session.commit()
        body = (
            f"{self.account.email} added you as an operator of {view.event.name!r} on Glassbowl."
            f"\n\nSign in with this email address at {self.app_url}/sign-in to run its draws."
        )
        await self.email.send(EmailMessage(email, "You're an operator on Glassbowl", body))
        return Member(invitee.id, email, Role.OPERATOR)
