"""Event routes: thin, the service decides what's allowed."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, EmailStr, StringConstraints

from glassbowl_server.api.deps import EventServiceDep
from glassbowl_server.models import Role
from glassbowl_server.repositories.events import EventView, Member

router = APIRouter(tags=["events"])

EventName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class EventIn(BaseModel):
    name: EventName


class EventOut(BaseModel):
    id: uuid.UUID
    name: str
    role: Role
    frozen_at: datetime | None
    pool_root: str | None
    """Merkle root of the frozen entry list, lowercase hex."""

    @classmethod
    def of(cls, view: EventView) -> "EventOut":
        event = view.event
        root = event.pool_root.hex() if event.pool_root else None
        return cls(
            id=event.id, name=event.name, role=view.role, frozen_at=event.frozen_at, pool_root=root
        )


class InviteIn(BaseModel):
    email: EmailStr


class MemberOut(BaseModel):
    account_id: uuid.UUID
    email: str
    role: Role

    @classmethod
    def of(cls, member: Member) -> "MemberOut":
        return cls(account_id=member.account_id, email=member.email, role=member.role)


@router.post("/events", status_code=status.HTTP_201_CREATED)
async def create_event(body: EventIn, events: EventServiceDep) -> EventOut:
    return EventOut.of(await events.create(body.name))


@router.get("/events")
async def list_events(events: EventServiceDep) -> list[EventOut]:
    return [EventOut.of(view) for view in await events.list_mine()]


@router.get("/events/{event_id}")
async def get_event(event_id: uuid.UUID, events: EventServiceDep) -> EventOut:
    return EventOut.of(await events.get(event_id))


@router.patch("/events/{event_id}")
async def rename_event(event_id: uuid.UUID, body: EventIn, events: EventServiceDep) -> EventOut:
    return EventOut.of(await events.rename(event_id, body.name))


@router.get("/events/{event_id}/members")
async def list_members(event_id: uuid.UUID, events: EventServiceDep) -> list[MemberOut]:
    return [MemberOut.of(member) for member in await events.members(event_id)]


@router.post("/events/{event_id}/operators", status_code=status.HTTP_201_CREATED)
async def invite_operator(
    event_id: uuid.UUID, body: InviteIn, events: EventServiceDep
) -> MemberOut:
    return MemberOut.of(await events.invite_operator(event_id, body.email))


class AuditHeadOut(BaseModel):
    seq: int
    hash: str
    """Lowercase hex SHA-256; 64 zeros before the first record."""


@router.get("/events/{event_id}/audit/head")
async def audit_head(event_id: uuid.UUID, events: EventServiceDep) -> AuditHeadOut:
    """The latest audit record's hash, for the audit page and the presenter window to show."""
    head = await events.audit_head(event_id)
    return AuditHeadOut(seq=head.seq, hash=head.hash.hex())
