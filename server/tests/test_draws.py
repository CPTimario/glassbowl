"""Rounds, batch draws and the resolver, end to end against Postgres with a fake drand."""

import asyncio
import csv
import io
import json
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fakes import FakeBeacons, FakeClock, SignIn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from glassbowl_draw.drand import round_at, round_time
from glassbowl_draw.raffle import Entry, replay_json
from glassbowl_server.csrf import CLIENT_HEADER
from glassbowl_server.db import create_engine, create_sessionmaker
from glassbowl_server.draws.resolver import Resolver
from glassbowl_server.repositories import events as event_repository
from glassbowl_server.repositories.audit import AuditRepository
from glassbowl_server.repositories.draws import PendingBatchRepository

pytestmark = pytest.mark.db

VECTORS = json.loads((Path(__file__).parents[2] / "vectors" / "raffle.json").read_text())
CASE = next(c for c in VECTORS["cases"] if c["name"].startswith("two rounds, round 2 excludes"))


def _vector_csv() -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["id", "name"])
    for entry in VECTORS["entries"]:
        writer.writerow([entry["id"], entry["private"]["name"]])
    return out.getvalue().encode()


def _frozen_event(client: TestClient) -> str:
    event_id: str = client.post("/events", json={"name": "Spring fair"}).json()["id"]
    response = client.post(
        f"/events/{event_id}/entries/import",
        files={"file": ("list.csv", _vector_csv())},
        data={"id_column": "id", "label_column": "name"},
    )
    assert response.status_code == 200, response.text
    assert client.post(f"/events/{event_id}/entries/freeze").status_code == 200
    return event_id


def _round(client: TestClient, event_id: str, **settings: Any) -> dict[str, Any]:
    body = {"prize": "Hamper", "winners": 2, "batch_size": 2} | settings
    response = client.post(f"/events/{event_id}/rounds", json=body)
    assert response.status_code == 201, response.text
    round_: dict[str, Any] = response.json()
    return round_


def _draw(client: TestClient, event_id: str, number: int = 1) -> dict[str, Any]:
    response = client.post(f"/events/{event_id}/rounds/{number}/batches")
    assert response.status_code == 201, response.text
    batch: dict[str, Any] = response.json()
    return batch


def _resolve(client: TestClient) -> int:
    """One resolver pass, run on the app's own event loop."""
    assert client.portal is not None
    resolver: Resolver = client.app.state.resolver  # type: ignore[attr-defined]
    return client.portal.call(resolver.resolve_due)


def _at(beacon_round: int) -> datetime:
    return datetime.fromtimestamp(round_time(beacon_round), UTC)


async def _audit(url: str, event_id: str) -> list[tuple[str, dict[str, Any]]]:
    engine = create_engine(url)
    async with create_sessionmaker(engine)() as session:
        records = await AuditRepository(session, uuid.UUID(event_id)).records()
    await engine.dispose()
    return [(r.type, dict(r.payload)) for r in records]


def test_configure_freeze_commit_resolve_matches_the_vectors(
    sign_in: SignIn,
    clock: FakeClock,
    beacons: FakeBeacons,
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The vector case's commits and beacons, driven through the API and the resolver, give the
    vector case's commitments and winners byte for byte."""
    ada = sign_in("ada@example.com")
    # The event's UUID is the raffle ID, so the event takes the vectors' one.
    vector_id = uuid.UUID(VECTORS["raffleId"])
    monkeypatch.setattr(event_repository, "uuid", SimpleNamespace(uuid4=lambda: vector_id))
    event_id = _frozen_event(ada)
    monkeypatch.undo()
    assert event_id == str(vector_id)
    _round(ada, event_id, winners=4, batch_size=2)
    _round(ada, event_id, winners=3, batch_size=3, prior_winners="EXCLUDE")
    commits = [e for e in CASE["events"] if e["type"] == "commit"]
    reveals = [e for e in CASE["events"] if e["type"] == "reveal"]

    for commit, reveal in zip(commits, reveals, strict=True):
        # Time the draw so the server picks the vector's beacon round, 10 s ahead.
        clock.now = _at(commit["beaconRound"]) - timedelta(seconds=10)
        beacons.latest = commit["beaconRound"] - 4
        batch = _draw(ada, event_id, commit["round"])
        assert batch["beacon_round"] == commit["beaconRound"]
        assert batch["status"] == "COMMITTED" and batch["winners"] == []
        assert _resolve(ada) == 0  # not due yet
        clock.now = _at(commit["beaconRound"])
        beacons.publish(commit["beaconRound"], bytes.fromhex(reveal["beaconRandomness"]))
        assert _resolve(ada) == 1

    states = [ada.get(f"/events/{event_id}/rounds/{n}").json() for n in (1, 2)]
    served = [b for state in states for b in state["batches"]]
    expected = CASE["batches"]
    assert [b["commitment"] for b in served] == [b["commitment"] for b in expected]
    assert [b["commitment_hash"] for b in served] == [b["commitmentHash"] for b in expected]
    assert [[w["id"] for w in b["winners"]] for b in served] == [b["winners"] for b in expected]
    assert served[0]["commitment"]["poolRoot"] == ada.get(f"/events/{event_id}").json()["pool_root"]
    assert served[0]["winners"][0]["label"] in {e["private"]["name"] for e in VECTORS["entries"]}
    assert states[0]["drawn"] == 4 and states[1]["drawn"] == 3

    # The log alone reproduces them with the reference engine.
    audit = asyncio.run(_audit(database_url, event_id))
    logged = [p["event"] for t, p in audit if t.startswith("draw.")]
    entries = [Entry(e["id"], e["private"]) for e in VECTORS["entries"]]
    assert [b.to_json() for b in replay_json(event_id, entries, logged)] == expected
    reveal_records = [p for t, p in audit if t == "draw.reveal"]
    assert reveal_records[0]["beacon"]["round"] == commits[0]["beaconRound"]


def test_a_restart_during_a_pending_batch_resolves_it_exactly_once(
    make_app: Callable[[], FastAPI],
    sign_in: SignIn,
    clock: FakeClock,
    beacons: FakeBeacons,
    database_url: str,
) -> None:
    ada = sign_in("ada@example.com")
    event_id = _frozen_event(ada)
    _round(ada, event_id)
    batch = _draw(ada, event_id)
    ada.__exit__(None, None, None)  # the server goes away with the batch pending

    clock.now = _at(batch["beacon_round"]) + timedelta(seconds=30)
    beacons.publish(batch["beacon_round"], bytes(range(32)))
    with (
        TestClient(make_app(), headers={CLIENT_HEADER: "t"}) as first,
        TestClient(make_app(), headers={CLIENT_HEADER: "t"}) as second,
    ):
        # Two resolvers (a restarted server and a second instance) race for the same batch.
        resolver_a = first.app.state.resolver  # type: ignore[attr-defined]
        resolver_b = second.app.state.resolver  # type: ignore[attr-defined]

        async def both() -> list[int]:
            return list(await asyncio.gather(resolver_a.resolve_due(), resolver_b.resolve_due()))

        assert sorted(first.portal.call(both)) == [0, 1]  # type: ignore[union-attr]
        assert _resolve(first) == 0  # and nothing is left to resolve

    audit = asyncio.run(_audit(database_url, event_id))
    assert [t for t, _ in audit].count("draw.reveal") == 1


def test_a_crash_between_fetching_and_logging_leaves_the_batch_to_be_resolved_again(
    sign_in: SignIn,
    clock: FakeClock,
    beacons: FakeBeacons,
    database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ada = sign_in("ada@example.com")
    event_id = _frozen_event(ada)
    _round(ada, event_id)
    batch = _draw(ada, event_id)
    clock.now = _at(batch["beacon_round"])
    beacons.publish(batch["beacon_round"], bytes(range(32)))

    original = AuditRepository.append
    calls = 0

    async def failing_once(self: AuditRepository, *args: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConnectionError("the database went away")
        return await original(self, *args)

    monkeypatch.setattr(AuditRepository, "append", failing_once)
    assert _resolve(ada) == 0
    assert _resolve(ada) == 1
    state = ada.get(f"/events/{event_id}/rounds/1").json()
    assert state["batches"][0]["status"] == "REVEALED"
    assert [t for t, _ in asyncio.run(_audit(database_url, event_id))].count("draw.reveal") == 1


def test_a_batch_is_voided_when_drand_stays_unavailable_and_can_be_recommitted(
    sign_in: SignIn, clock: FakeClock, beacons: FakeBeacons
) -> None:
    ada = sign_in("ada@example.com")
    event_id = _frozen_event(ada)
    _round(ada, event_id)
    first = _draw(ada, event_id)

    clock.now = _at(first["beacon_round"]) + timedelta(seconds=119)
    assert _resolve(ada) == 0  # still within the two minutes
    clock.now = _at(first["beacon_round"]) + timedelta(minutes=2)
    assert _resolve(ada) == 1

    state = ada.get(f"/events/{event_id}/rounds/1").json()
    assert state["batches"][0]["status"] == "VOIDED"
    assert state["batches"][0]["void_reason"] == "BeaconUnavailable"
    second = _draw(ada, event_id)  # a new commitment for the same batch
    assert (second["batch"], second["beacon_round"] > first["beacon_round"]) == (1, True)
    assert second["commitment_hash"] != first["commitment_hash"]


def test_batches_follow_the_round_settings_until_the_round_is_complete(
    sign_in: SignIn, clock: FakeClock, beacons: FakeBeacons
) -> None:
    ada = sign_in("ada@example.com")
    event_id = _frozen_event(ada)
    _round(ada, event_id, winners=5, batch_size=2, alternates=1)
    sizes = []
    for _ in range(3):
        batch = _draw(ada, event_id)
        sizes.append((batch["batch"], batch["batch_size"], batch["commitment"]["alternates"]))
        clock.now = _at(batch["beacon_round"])
        beacons.publish(batch["beacon_round"], bytes([batch["batch"]]) * 32)
        assert _resolve(ada) == 1
    assert sizes == [(1, 2, 1), (2, 2, 1), (3, 1, 1)]  # the last batch takes what's left
    response = ada.post(f"/events/{event_id}/rounds/1/batches")
    assert response.status_code == 409 and "winners" in response.json()["error"]["message"]
    winners = [
        w["id"]
        for b in ada.get(f"/events/{event_id}/rounds/1").json()["batches"]
        for w in b["winners"]
    ]
    assert len(winners) == len(set(winners)) == 5


def test_drawing_needs_a_frozen_list_and_one_batch_at_a_time(sign_in: SignIn) -> None:
    ada = sign_in("ada@example.com")
    event_id = ada.post("/events", json={"name": "Fair"}).json()["id"]
    ada.post(f"/events/{event_id}/entries/paste", json={"text": "Ada\nBob\nCy"})
    _round(ada, event_id)
    unfrozen = ada.post(f"/events/{event_id}/rounds/1/batches")
    assert unfrozen.status_code == 409 and "freeze" in unfrozen.json()["error"]["message"]

    ada.post(f"/events/{event_id}/entries/freeze")
    _draw(ada, event_id)
    pending = ada.post(f"/events/{event_id}/rounds/1/batches")
    assert pending.status_code == 409 and "waiting" in pending.json()["error"]["message"]
    assert ada.post(f"/events/{event_id}/rounds/9/batches").status_code == 404


def test_a_commitment_never_names_a_round_drand_has_published(
    clock: FakeClock, beacons: FakeBeacons, sign_in: SignIn
) -> None:
    ada = sign_in("ada@example.com")
    event_id = _frozen_event(ada)
    _round(ada, event_id)
    # The server's clock is behind drand's: the round 10 s ahead by its clock is already out.
    beacons.latest = round_at((clock.now + timedelta(seconds=10)).timestamp())
    response = ada.post(f"/events/{event_id}/rounds/1/batches")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "beacon_round_already_past"

    beacons.latest = None  # drand unreachable: nothing to check against, so no commitment
    response = ada.post(f"/events/{event_id}/rounds/1/batches")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "beacon_unavailable"
    assert ada.get(f"/events/{event_id}/rounds/1").json()["batches"] == []


def test_a_batch_whose_beacons_are_all_forged_is_voided_with_its_own_reason(
    sign_in: SignIn, clock: FakeClock, beacons: FakeBeacons
) -> None:
    ada = sign_in("ada@example.com")
    event_id = _frozen_event(ada)
    _round(ada, event_id)
    batch = _draw(ada, event_id)
    beacons.forged.add(batch["beacon_round"])
    clock.now = _at(batch["beacon_round"])
    assert _resolve(ada) == 0  # retried: a relay may still serve the genuine beacon
    clock.now += timedelta(minutes=2)
    assert _resolve(ada) == 1
    voided = ada.get(f"/events/{event_id}/rounds/1").json()["batches"][0]
    assert (voided["status"], voided["void_reason"]) == ("VOIDED", "BeaconSignatureInvalid")


def test_rounds_are_drawn_in_order(sign_in: SignIn, clock: FakeClock, beacons: FakeBeacons) -> None:
    ada = sign_in("ada@example.com")
    event_id = _frozen_event(ada)
    _round(ada, event_id, winners=2, batch_size=1)
    _round(ada, event_id, winners=1, batch_size=1)
    skipped = ada.post(f"/events/{event_id}/rounds/2/batches")
    assert skipped.status_code == 409 and "finish round 1" in skipped.json()["error"]["message"]
    for _ in range(2):
        batch = _draw(ada, event_id)
        clock.now = _at(batch["beacon_round"])
        beacons.publish(batch["beacon_round"], bytes([batch["batch"]]) * 32)
        assert _resolve(ada) == 1
    assert _draw(ada, event_id, 2)["round"] == 2


def test_the_resolver_queries_only_while_batches_are_pending(
    sign_in: SignIn, clock: FakeClock, beacons: FakeBeacons, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neon's free compute sleeps only after 5 idle minutes, so an idle resolver mustn't poll."""
    ada = sign_in("ada@example.com")
    event_id = _frozen_event(ada)
    _round(ada, event_id, winners=2, batch_size=1)
    first = _draw(ada, event_id)  # left by a previous run of the server
    clock.now = _at(first["beacon_round"])
    beacons.publish(first["beacon_round"], bytes(32))

    queries = 0
    original_due, original_next = PendingBatchRepository.due, PendingBatchRepository.next_due

    async def due(self: PendingBatchRepository, *args: Any) -> Any:
        nonlocal queries
        queries += 1
        return await original_due(self, *args)

    async def next_due(self: PendingBatchRepository) -> Any:
        nonlocal queries
        queries += 1
        return await original_next(self)

    monkeypatch.setattr(PendingBatchRepository, "due", due)
    monkeypatch.setattr(PendingBatchRepository, "next_due", next_due)
    resolver: Resolver = ada.app.state.resolver  # type: ignore[attr-defined]
    resolver.settings = resolver.settings.model_copy(
        update={"resolver_interval": timedelta(milliseconds=50)}
    )
    assert ada.portal is not None
    task = ada.portal.start_task_soon(resolver.run)
    try:
        # At startup it resolves what was left pending, then goes quiet.
        _wait_for(lambda: _statuses(ada, event_id) == ["REVEALED"])
        settled = queries
        time.sleep(0.5)
        assert queries == settled

        second = _draw(ada, event_id)  # the commit wakes it
        _wait_for(lambda: queries > settled)
        clock.now = _at(second["beacon_round"])
        beacons.publish(second["beacon_round"], bytes(32))
        ada.portal.call(resolver.notify)
        _wait_for(lambda: _statuses(ada, event_id) == ["REVEALED", "REVEALED"])
        settled = queries
        time.sleep(0.5)
        assert queries == settled
    finally:
        task.cancel()


def _statuses(client: TestClient, event_id: str) -> list[str]:
    return [b["status"] for b in client.get(f"/events/{event_id}/rounds/1").json()["batches"]]


def _wait_for(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)


def test_round_settings_are_fixed_once_the_round_starts(sign_in: SignIn) -> None:
    ada = sign_in("ada@example.com")
    event_id = _frozen_event(ada)
    _round(ada, event_id)
    body = {"prize": "Bike", "winners": 3, "batch_size": 1}
    updated = ada.put(f"/events/{event_id}/rounds/1", json=body).json()
    assert (updated["prize"], updated["alternates"], updated["prior_winners"]) == (
        "Bike",
        1,
        "EXCLUDE",
    )
    _draw(ada, event_id)
    assert ada.put(f"/events/{event_id}/rounds/1", json=body).status_code == 409
    bad = ada.post(f"/events/{event_id}/rounds", json={"prize": "x", "winners": 1, "batch_size": 2})
    assert bad.status_code == 422


def test_operators_draw_but_only_the_owner_configures_rounds(sign_in: SignIn) -> None:
    ada = sign_in("ada@example.com")
    event_id = _frozen_event(ada)
    _round(ada, event_id)
    ada.post(f"/events/{event_id}/operators", json={"email": "cy@example.com"})
    cy, bob = sign_in("cy@example.com"), sign_in("bob@example.com")
    body = {"prize": "x", "winners": 1, "batch_size": 1}
    assert cy.post(f"/events/{event_id}/rounds", json=body).status_code == 403
    assert cy.put(f"/events/{event_id}/rounds/1", json=body).status_code == 403
    assert cy.post(f"/events/{event_id}/rounds/1/batches").status_code == 201
    assert cy.get(f"/events/{event_id}/rounds/1").status_code == 200
    assert bob.post(f"/events/{event_id}/rounds/1/batches").status_code == 404
    assert bob.get(f"/events/{event_id}/rounds").status_code == 404
