"""Events' logos. Only services build this, after authorising the caller for the event."""

import hashlib
import uuid

from sqlalchemy import ScalarSelect, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.models import Event, EventLogo
from glassbowl_server.rules.logos import Logo


def logo_digest() -> ScalarSelect[bytes]:
    """The event's logo digest, per event row, or NULL without one."""
    return select(EventLogo.digest).where(EventLogo.event_id == Event.id).scalar_subquery()


class LogoRepository:
    def __init__(self, session: AsyncSession, event_id: uuid.UUID) -> None:
        self.session = session
        self.event_id = event_id

    async def get(self) -> EventLogo | None:
        return await self.session.get(EventLogo, self.event_id)

    async def digest(self) -> bytes | None:
        query = select(EventLogo.digest).where(EventLogo.event_id == self.event_id)
        return await self.session.scalar(query)

    async def put(self, logo: Logo) -> bytes:
        """Store ``logo`` in place of the event's last; returns its digest."""
        digest = hashlib.sha256(logo.data).digest()
        await self.remove()
        self.session.add(
            EventLogo(
                event_id=self.event_id,
                content_type=logo.content_type,
                data=logo.data,
                digest=digest,
            )
        )
        await self.session.flush()
        return digest

    async def remove(self) -> bool:
        result = await self.session.execute(
            delete(EventLogo).where(EventLogo.event_id == self.event_id)
        )
        return bool(result.rowcount)  # type: ignore[attr-defined]
