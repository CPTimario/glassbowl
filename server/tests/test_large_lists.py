"""Large lists: replays kept between requests, the beacon lead under a slow replay, a responsive
event loop during heavy work, and a benchmark at 5,000 and 20,000 entries (issue #51)."""

import asyncio
import csv
import io
import statistics
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from drawing import add_round, at, audit_records, draw, frozen_event, resolve, revealed
from fakes import FakeBeacons, FakeClock, SignIn
from fastapi.testclient import TestClient
from paid import set_plan
from xlsx import workbook

from glassbowl_draw.drand import round_at
from glassbowl_draw.raffle import Batch, Replay
from glassbowl_server.draws.replays import EntrySource, Replays
from glassbowl_server.models import Plan
from glassbowl_server.repositories.entries import EntryRepository

pytestmark = pytest.mark.db

ORGANISER = "org@example.com"


@pytest.fixture
def applied(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    """Counts of events each replay step applies, and of full list loads (as -1)."""
    counts: list[int] = []
    extend_json = Replay.extend_json
    for_replay = EntryRepository.for_replay

    def counting_extend(self: Replay, events: Any) -> None:
        events = list(events)
        counts.append(len(events))
        extend_json(self, events)

    async def counting_for_replay(self: EntryRepository) -> Any:
        counts.append(-1)
        return await for_replay(self)

    monkeypatch.setattr(Replay, "extend_json", counting_extend)
    monkeypatch.setattr(EntryRepository, "for_replay", counting_for_replay)
    yield counts


def test_round_reads_dont_replay_the_log(
    sign_in: SignIn, clock: FakeClock, beacons: FakeBeacons, applied: list[int]
) -> None:
    client = sign_in(ORGANISER)
    event_id = frozen_event(client)
    add_round(client, event_id, winners=6, batch_size=2)
    for _ in range(2):
        revealed(client, clock, beacons, event_id)

    applied.clear()
    for _ in range(3):
        assert client.get(f"/events/{event_id}/rounds/1").status_code == 200
    assert applied == []  # nothing replayed, and the list wasn't even loaded

    batch = draw(client, event_id)
    applied.clear()
    state = client.get(f"/events/{event_id}/rounds/1").json()
    assert state["batches"][-1]["status"] == "COMMITTED"
    assert applied == [1]  # just the new commit

    clock.now = at(batch["beacon_round"])
    beacons.publish(batch["beacon_round"], b"\x07" * 32)
    assert resolve(client) == 1
    applied.clear()
    assert client.get(f"/events/{event_id}/rounds/1").json()["batches"][-1]["winners"]
    assert applied == [1]


def test_the_first_draw_checks_its_commit_without_replaying_from_scratch(
    sign_in: SignIn, applied: list[int]
) -> None:
    client = sign_in(ORGANISER)
    event_id = frozen_event(client)
    add_round(client, event_id)
    applied.clear()
    draw(client, event_id)
    # The list is loaded once, before the beacon round is picked; checking the commit then
    # extends that replay by one event instead of loading and hashing the list again.
    assert applied == [-1, 1]


def test_a_cold_replay_matches_the_kept_one(
    sign_in: SignIn, clock: FakeClock, beacons: FakeBeacons
) -> None:
    client = sign_in(ORGANISER)
    event_id = frozen_event(client)
    add_round(client, event_id, winners=6, batch_size=2)
    for _ in range(3):
        revealed(client, clock, beacons, event_id)
    kept = client.get(f"/events/{event_id}/rounds/1").json()
    client.app.state.replays.clear()  # type: ignore[attr-defined]  # as after a restart
    assert client.get(f"/events/{event_id}/rounds/1").json() == kept


class SlowReplays(Replays):
    """Replays that take ``logged`` seconds of the fake clock for logged events, and ``checking``
    seconds for a step being checked before it's logged (the commit in ``draw_batch``)."""

    def __init__(self, clock: FakeClock, *, logged: float = 0, checking: float = 0) -> None:
        super().__init__()
        self.clock, self.logged, self.checking = clock, logged, checking

    async def batches(
        self,
        event_id: uuid.UUID,
        events: list[dict[str, Any]],
        entries: EntrySource,
        *,
        keep: bool = True,
        prepare: bool = False,
    ) -> list[Batch]:
        result = await super().batches(event_id, events, entries, keep=keep, prepare=prepare)
        self.clock.advance(timedelta(seconds=self.logged if keep else self.checking))
        return result


def test_the_beacon_round_is_picked_after_a_slow_replay(sign_in: SignIn, clock: FakeClock) -> None:
    client = sign_in(ORGANISER)
    event_id = frozen_event(client)
    add_round(client, event_id)
    client.app.state.replays = SlowReplays(clock, logged=30)  # type: ignore[attr-defined]
    before = clock.now
    batch = draw(client, event_id)
    # Picked after the 30 s replay, so still ``beacon_lead`` ahead of when it's logged.
    assert batch["beacon_round"] >= round_at((before + timedelta(seconds=40)).timestamp())


def _refused_without_a_commit(client: TestClient, database_url: str, event_id: str) -> None:
    response = client.post(f"/events/{event_id}/rounds/1/batches")
    assert response.status_code == 503, response.text
    assert response.json()["error"]["code"] == "beacon_lead_too_short"
    records = asyncio.run(audit_records(database_url, event_id))
    assert not any(kind == "draw.commit" for kind, _ in records)
    assert client.get(f"/events/{event_id}/rounds/1").json()["batches"] == []


def test_a_commit_whose_lead_ran_out_during_the_replay_is_refused(
    sign_in: SignIn, clock: FakeClock, database_url: str
) -> None:
    client = sign_in(ORGANISER)
    event_id = frozen_event(client)
    add_round(client, event_id)
    replays = SlowReplays(clock, checking=8)  # a 10 s lead, 8 s of it spent checking the commit
    client.app.state.replays = replays  # type: ignore[attr-defined]
    _refused_without_a_commit(client, database_url, event_id)

    replays.checking = 0  # drawing again picks a later round
    assert draw(client, event_id)["beacon_round"] > round_at(clock.now.timestamp())


def test_drand_running_ahead_of_a_slow_clock_also_refuses_the_commit(
    sign_in: SignIn, clock: FakeClock, beacons: FakeBeacons, database_url: str
) -> None:
    client = sign_in(ORGANISER)
    event_id = frozen_event(client)
    add_round(client, event_id)
    # By this server's clock the beacon is ~10 s away, but drand has already published the round
    # before it: it's due within 3 s of when drand was asked, and 1 s of that goes on the replay.
    picked = round_at((clock.now + timedelta(seconds=10)).timestamp())
    beacons.latest = picked - 1
    client.app.state.replays = SlowReplays(clock, checking=1)  # type: ignore[attr-defined]
    _refused_without_a_commit(client, database_url, event_id)


# --- a responsive event loop ----------------------------------------------------------------


def _people(count: int) -> list[list[object]]:
    rows: list[list[object]] = [["Name", "Email", "Phone", "Table"]]
    rows += [
        [f"Person {n}", f"person{n}@example.com", f"+44 7700 {n:06d}", n % 40]
        for n in range(1, count + 1)
    ]
    return rows


def _csv(rows: list[list[object]]) -> bytes:
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return out.getvalue().encode()


def _import(client: TestClient, event_id: str, name: str, data: bytes) -> float:
    started = time.perf_counter()
    response = client.post(
        f"/events/{event_id}/entries/import",
        files={"file": (name, data)},
        data={"label_column": "Name"},
    )
    assert response.status_code == 200, response.text
    return time.perf_counter() - started


def _latencies_while(
    client: TestClient, paths: list[str], work: threading.Thread
) -> list[tuple[str, float]]:
    """Request ``paths`` in turn while ``work`` runs; the time each took."""
    latencies: list[tuple[str, float]] = []
    work.start()
    while work.is_alive():
        for path in paths:
            started = time.perf_counter()
            assert client.get(path).status_code == 200
            latencies.append((path, round(time.perf_counter() - started, 3)))
    work.join()
    return latencies


BATCHES = 50

PROMPT = 0.5
"""Seconds within which a request must be answered while heavy work runs. Without the CPU
workers, the import below holds the event loop for over a second (more on a slow CI runner)."""


def test_requests_are_answered_during_a_large_import_and_draw(
    sign_in: SignIn, clock: FakeClock, beacons: FakeBeacons, database_url: str
) -> None:
    client = sign_in(ORGANISER)
    other = frozen_event(client)
    add_round(client, other)
    paths = ["/health", f"/events/{other}/rounds/1"]
    event_id = client.post("/events", json={"name": "Big fair"}).json()["id"]
    set_plan(database_url, event_id, Plan.CUSTOM, 5_000)  # over the Event Pass's limit
    data = workbook({"People": _people(5_000)})

    importing = threading.Thread(target=_import, args=(client, event_id, "list.xlsx", data))
    latencies = _latencies_while(client, paths, importing)
    assert len(latencies) >= 4, "the import finished before the loop could be checked"
    assert max(t for _, t in latencies) < PROMPT, latencies

    assert client.post(f"/events/{event_id}/entries/freeze").status_code == 200
    add_round(client, event_id, winners=10 * BATCHES, batch_size=10)
    for _ in range(BATCHES - 1):
        revealed(client, clock, beacons, event_id)
    # The next draw replays all of that from scratch, as the first draw after a restart does.
    client.app.state.replays.clear()  # type: ignore[attr-defined]
    drawing = threading.Thread(target=draw, args=(client, event_id))
    latencies = _latencies_while(client, paths, drawing)
    assert len(latencies) >= 4, "the draw finished before the loop could be checked"
    assert max(t for _, t in latencies) < PROMPT, latencies


# --- benchmark ------------------------------------------------------------------------------


def _round_of_batches(
    client: TestClient, clock: FakeClock, beacons: FakeBeacons, event_id: str
) -> dict[str, list[float]]:
    """Draw and reveal a round of ``BATCHES`` batches of 10, reading the round after each step as
    the console does. Returns how long each draw and each round read took."""
    add_round(client, event_id, winners=10 * BATCHES, batch_size=10)
    took: dict[str, list[float]] = {"draw": [], "round read": []}
    for _ in range(BATCHES):
        started = time.perf_counter()
        batch = draw(client, event_id)
        took["draw"].append(time.perf_counter() - started)
        clock.now = at(batch["beacon_round"])
        beacons.publish(batch["beacon_round"], bytes([batch["beacon_round"] % 256]) * 32)
        assert resolve(client) == 1
        started = time.perf_counter()
        assert client.get(f"/events/{event_id}/rounds/1").status_code == 200
        took["round read"].append(time.perf_counter() - started)
    return took


@pytest.mark.slow
@pytest.mark.benchmark
@pytest.mark.parametrize("size", [5_000, 20_000])
def test_benchmark(  # noqa: PLR0917
    sign_in: SignIn,
    clock: FakeClock,
    beacons: FakeBeacons,
    size: int,
    capsys: Any,
    database_url: str,
) -> None:
    client = sign_in(ORGANISER)
    rows = _people(size)
    timings: dict[str, float] = {}

    event_id = client.post("/events", json={"name": "CSV"}).json()["id"]
    timings["import CSV"] = _import(client, event_id, "list.csv", _csv(rows))
    event_id = client.post("/events", json={"name": "Excel"}).json()["id"]
    set_plan(database_url, event_id, Plan.CUSTOM, size)  # over the free limit
    timings["import Excel"] = _import(client, event_id, "list.xlsx", workbook({"People": rows}))

    started = time.perf_counter()
    assert client.post(f"/events/{event_id}/entries/freeze").status_code == 200
    timings["freeze"] = time.perf_counter() - started

    started = time.perf_counter()
    took = _round_of_batches(client, clock, beacons, event_id)
    timings[f"round of {BATCHES} batches"] = time.perf_counter() - started
    for step, times in took.items():
        # The first of each replays from scratch (nothing kept yet); the rest are incremental.
        timings[f"{step}: first"] = times[0]
        timings[f"{step}: median of the rest"] = statistics.median(times[1:])
        timings[f"{step}: slowest of the rest"] = max(times[1:])

    client.app.state.replays.clear()  # type: ignore[attr-defined]
    started = time.perf_counter()
    assert client.get(f"/events/{event_id}/rounds/1").status_code == 200
    timings[f"cold round read ({BATCHES} batches)"] = time.perf_counter() - started

    with capsys.disabled():
        print(f"\n{size:,} entries:")
        for step, seconds in timings.items():
            print(f"  {step:<34} {seconds:6.2f} s")
