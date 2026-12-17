"""Putting a test's event on a paid plan, as the payment webhook (#35) or a grant (#50) will:
for tests of what only paid events have, such as operators."""

import asyncio
import uuid

from fakes import FakeClock
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from glassbowl_server.db import create_engine, create_sessionmaker
from glassbowl_server.models import Plan
from glassbowl_server.services.plans import PlanService


async def change_plan(
    session: AsyncSession,
    event_id: uuid.UUID,
    plan: Plan = Plan.PASS,
    entry_limit: int | None = None,
) -> None:
    await PlanService(session, FakeClock()).change(event_id, plan, entry_limit)


def set_plan(
    url: str, event_id: str, plan: Plan = Plan.PASS, entry_limit: int | None = None
) -> None:
    """Change the event's plan, before its list is frozen."""

    async def change() -> None:
        engine = create_engine(url)
        async with create_sessionmaker(engine)() as session:
            await change_plan(session, uuid.UUID(event_id), plan, entry_limit)
        await engine.dispose()

    asyncio.run(change())


def paid_event(client: TestClient, url: str, name: str = "Spring fair") -> str:
    """A new event on the Event Pass."""
    event_id: str = client.post("/events", json={"name": name}).json()["id"]
    set_plan(url, event_id)
    return event_id


def event_with(client: TestClient, count: int, name: str = "Spring fair") -> str:
    """A new free event with ``count`` entries, imported as a CSV."""
    event_id: str = client.post("/events", json={"name": name}).json()["id"]
    rows = "\n".join(["name", *(f"Entrant {n}" for n in range(1, count + 1))])
    response = client.post(
        f"/events/{event_id}/entries/import",
        files={"file": ("list.csv", rows.encode())},
        data={"label_column": "name"},
    )
    assert response.status_code == 200, response.text
    return event_id
