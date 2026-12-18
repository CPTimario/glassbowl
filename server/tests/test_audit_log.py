"""The audit log in Postgres: appends from the services, the append-only guards, and tampering."""

import asyncio
import uuid
from collections.abc import Sequence

import pytest
from fakes import FakeClock, Outbox, SignIn
from paid import change_plan, set_plan
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from glassbowl_server.audit.chain import AuditRecord, ChainBrokenError, Head, verify_chain
from glassbowl_server.db import create_engine, create_sessionmaker
from glassbowl_server.errors import PlanLimitExceededError
from glassbowl_server.repositories.accounts import AccountRepository
from glassbowl_server.repositories.audit import AuditRepository
from glassbowl_server.repositories.events import EventRepository
from glassbowl_server.services.events import EventService

pytestmark = pytest.mark.db


async def _execute(url: str, statements: Sequence[str]) -> None:
    engine = create_engine(url)
    try:
        async with engine.begin() as connection:
            for statement in statements:
                await connection.execute(text(statement))
    finally:
        await engine.dispose()


async def _records(url: str, event_id: uuid.UUID) -> list[AuditRecord]:
    engine = create_engine(url)
    async with create_sessionmaker(engine)() as session:
        records = await AuditRepository(session, event_id).records()
    await engine.dispose()
    return records


def _event_with_history(sign_in: SignIn, url: str) -> uuid.UUID:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Spring fair"}).json()["id"]
    ada.patch(f"/events/{event_id}", json={"name": "Summer fair"})
    set_plan(url, event_id)  # operators come with the Event Pass
    ada.post(f"/events/{event_id}/operators", json={"email": "cy@example.com"})
    return uuid.UUID(event_id)


def test_event_changes_are_logged_and_the_chain_verifies(
    sign_in: SignIn, database_url: str
) -> None:
    event_id = _event_with_history(sign_in, database_url)
    records = asyncio.run(_records(database_url, event_id))
    assert [(r.seq, r.type) for r in records] == [
        (1, "event.created"),
        (2, "event.renamed"),
        (3, "plan.changed"),
        (4, "member.added"),
    ]
    assert records[1].payload == {"name": "Summer fair"}
    assert records[2].payload == {"plan": "PASS"}
    assert "@" not in str(records[3].payload)  # account IDs, never emails
    assert verify_chain(event_id, records).hash == records[-1].hash


def test_members_see_the_head_hash_and_others_do_not(sign_in: SignIn, database_url: str) -> None:
    event_id = _event_with_history(sign_in, database_url)
    head = sign_in("cy@example.com").get(f"/events/{event_id}/audit/head").json()
    records = asyncio.run(_records(database_url, event_id))
    assert head == {"seq": 4, "hash": records[-1].hash.hex()}
    assert sign_in("bob@example.com").get(f"/events/{event_id}/audit/head").status_code == 404


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_events SET type = 'forged'",
        "DELETE FROM audit_events",
        "TRUNCATE audit_events CASCADE",
    ],
)
def test_the_trigger_rejects_changes_even_from_the_table_owner(
    sign_in: SignIn, owner_database_url: str, statement: str
) -> None:
    _event_with_history(sign_in, owner_database_url)
    with pytest.raises(DBAPIError, match="append-only"):
        asyncio.run(_execute(owner_database_url, [statement]))


@pytest.mark.parametrize(
    "statement",
    ["UPDATE audit_events SET type = 'forged'", "DELETE FROM audit_events"],
)
def test_the_app_role_has_no_update_or_delete_privilege(
    sign_in: SignIn, database_url: str, statement: str
) -> None:
    _event_with_history(sign_in, database_url)
    with pytest.raises(DBAPIError, match="permission denied"):
        asyncio.run(_execute(database_url, [statement]))


@pytest.mark.parametrize(
    "statement",
    ["DELETE FROM events", "TRUNCATE events CASCADE", "TRUNCATE event_members, events CASCADE"],
)
def test_the_app_role_cannot_remove_the_log_through_its_event(
    sign_in: SignIn, database_url: str, statement: str
) -> None:
    _event_with_history(sign_in, database_url)
    with pytest.raises(DBAPIError, match=r"foreign key|permission denied"):
        asyncio.run(_execute(database_url, [statement]))


async def _cut_tail(owner_url: str, event_id: uuid.UUID) -> None:
    await _execute(
        owner_url,
        [
            "SET LOCAL session_replication_role = replica",
            f"DELETE FROM audit_events WHERE event_id = '{event_id}' AND seq = 4",
        ],
    )


def test_a_cut_tail_is_detected_against_the_head_published_before(
    sign_in: SignIn, database_url: str, owner_database_url: str
) -> None:
    event_id = _event_with_history(sign_in, database_url)
    published = sign_in("ada@example.com").get(f"/events/{event_id}/audit/head").json()
    asyncio.run(_cut_tail(owner_database_url, event_id))
    records = asyncio.run(_records(database_url, event_id))
    verify_chain(event_id, records)  # on its own, the shorter chain still links up
    with pytest.raises(ChainBrokenError, match="cut"):
        verify_chain(
            event_id, records, published=Head(published["seq"], bytes.fromhex(published["hash"]))
        )


def test_tampering_that_bypasses_the_guards_is_detected(
    sign_in: SignIn, database_url: str, owner_database_url: str
) -> None:
    event_id = _event_with_history(sign_in, database_url)
    forge = [
        "SET LOCAL session_replication_role = replica",  # a superuser switching triggers off
        'UPDATE audit_events SET payload = \'{"name": "Forged fair"}\' WHERE seq = 2',
    ]
    asyncio.run(_execute(owner_database_url, forge))
    with pytest.raises(ChainBrokenError) as caught:
        verify_chain(event_id, asyncio.run(_records(database_url, event_id)))
    assert caught.value.seq == 2


async def _append_concurrently(url: str, count: int) -> uuid.UUID:
    engine = create_engine(url)
    make_session = create_sessionmaker(engine)
    async with make_session() as session:
        owner = await AccountRepository(session).get_or_create("ada@example.com")
        event_id = (await EventRepository(session, owner.id).create("Fair")).event.id
        await session.commit()
    clock = FakeClock()

    async def append(n: int) -> None:
        async with make_session() as session:
            await AuditRepository(session, event_id).append("note", {"n": n}, clock())
            await session.commit()

    await asyncio.gather(*(append(n) for n in range(count)))
    await engine.dispose()
    return event_id


def test_concurrent_appends_form_one_unbroken_chain(database_url: str) -> None:
    event_id = asyncio.run(_append_concurrently(database_url, 10))
    records = asyncio.run(_records(database_url, event_id))
    assert [r.seq for r in records] == list(range(1, 11))
    verify_chain(event_id, records)


async def _invite_and_rename_concurrently(url: str) -> uuid.UUID:
    engine = create_engine(url)
    make_session = create_sessionmaker(engine)
    async with make_session() as session:
        owner = await AccountRepository(session).get_or_create("ada@example.com")
        event_id = (await EventRepository(session, owner.id).create("Fair")).event.id
        await session.commit()
        await change_plan(session, event_id)

    async def invite(n: int) -> None:
        async with make_session() as session:
            service = EventService(session, owner, Outbox(), "http://app", FakeClock())
            await service.invite_operator(event_id, f"op{n}@example.com")

    async def rename(n: int) -> None:
        async with make_session() as session:
            service = EventService(session, owner, Outbox(), "http://app", FakeClock())
            await service.update(event_id, name=f"Fair {n}")

    # Three: the Event Pass allows that many operators (more at once is refused, under the lock).
    await asyncio.gather(*(invite(n) for n in range(3)), *(rename(n) for n in range(4)))
    await engine.dispose()
    return event_id


def test_concurrent_invites_and_renames_neither_deadlock_nor_break_the_chain(
    database_url: str,
) -> None:
    event_id = asyncio.run(_invite_and_rename_concurrently(database_url))
    records = asyncio.run(_records(database_url, event_id))
    assert len(records) == 1 + 3 + 4  # the plan change, then the invites and renames
    verify_chain(event_id, records)


async def _invite_five_at_once(url: str) -> list[BaseException | None]:
    engine = create_engine(url)
    make_session = create_sessionmaker(engine)
    async with make_session() as session:
        owner = await AccountRepository(session).get_or_create("ada@example.com")
        event_id = (await EventRepository(session, owner.id).create("Fair")).event.id
        await session.commit()
        await change_plan(session, event_id)

    async def invite(n: int) -> None:
        async with make_session() as session:
            service = EventService(session, owner, Outbox(), "http://app", FakeClock())
            await service.invite_operator(event_id, f"op{n}@example.com")

    outcomes = await asyncio.gather(*(invite(n) for n in range(5)), return_exceptions=True)
    await engine.dispose()
    return list(outcomes)


def test_invites_at_once_never_pass_the_operator_limit(database_url: str) -> None:
    outcomes = asyncio.run(_invite_five_at_once(database_url))
    refused = [o for o in outcomes if isinstance(o, PlanLimitExceededError)]
    assert (outcomes.count(None), len(refused)) == (3, 2)
