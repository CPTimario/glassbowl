"""An event's logo on the presenter window: paid plans only (``plans.check_logo``)."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server import logos, plans
from glassbowl_server.errors import NotFoundError
from glassbowl_server.repositories.entries import EntryRepository
from glassbowl_server.repositories.logos import LogoRepository
from glassbowl_server.services.events import EventService
from glassbowl_server.services.live import logo_url
from glassbowl_server.services.permissions import Action


class LogoService:
    def __init__(self, session: AsyncSession, events: EventService) -> None:
        self.session = session
        self.events = events

    async def upload(self, event_id: uuid.UUID, data: bytes) -> str:
        """Check and store the logo, replacing any earlier one. Returns its URL. Any time, before
        or after the freeze: it changes nothing about the draws, so it isn't logged."""
        await self.events.authorize(event_id, Action.EDIT_EVENT)
        logo = logos.check(data)
        # Under the event's lock: a refund taking the pass away can't slip in between.
        event = await EntryRepository(self.session, event_id).lock_event()
        plans.check_logo(event)
        digest = await LogoRepository(self.session, event_id).put(logo)
        await self.session.commit()
        return logo_url(event_id, digest)

    async def remove(self, event_id: uuid.UUID) -> None:
        await self.events.authorize(event_id, Action.EDIT_EVENT)
        await LogoRepository(self.session, event_id).remove()
        await self.session.commit()


async def public_logo(session: AsyncSession, event_id: uuid.UUID, digest: str) -> logos.Logo:
    """The logo at ``digest``. Anyone may load it; the event's public details name it only while
    its plan shows a logo."""
    stored = await LogoRepository(session, event_id).get()
    if stored is None or stored.digest.hex() != digest:
        raise NotFoundError("there's no such logo")
    return logos.Logo(stored.content_type, stored.data)
