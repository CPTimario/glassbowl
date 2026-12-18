"""The per-event replay cache: kept replays are reused only as prefixes of the log, and always give
what a full replay gives."""

import asyncio
import hashlib
import uuid
from collections.abc import Sequence
from typing import Any

import pytest

from glassbowl_draw.raffle import Commit, Entry, PriorWinners, ReplayError, Reveal, replay_json
from glassbowl_server.draws.log import event_json
from glassbowl_server.draws.replays import Replays
from glassbowl_server.repositories.entries import ReplayRow

EVENT = uuid.UUID("7d4f1c2a-9b3e-4f60-8a15-2c6e9d0b3f71")
ROWS = [
    ReplayRow(f"GB-{n:04d}", hashlib.sha256(str(n).encode()).hexdigest(), None) for n in range(30)
]


def log(batches: int) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for batch in range(1, batches + 1):
        events.append(event_json(Commit(1, batch, 2, 2, PriorWinners.EXCLUDE, 100 + batch)))
        events.append(event_json(Reveal(1, batch, bytes([batch]) * 32)))
    return events


def full_replay(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    entries = [Entry(r.public_id, private_hash=r.private_hash) for r in ROWS]
    return [b.to_json() for b in replay_json(str(EVENT), entries, events)]


class Loads:
    """The entry source, counting how often the list is loaded (a replay from scratch)."""

    def __init__(self) -> None:
        self.count = 0

    async def __call__(self) -> Sequence[ReplayRow]:
        self.count += 1
        return ROWS


def batches(replays: Replays, events: list[dict[str, Any]], loads: Loads, **kw: Any) -> Any:
    result = asyncio.run(replays.batches(EVENT, events, loads, **kw))
    return [b.to_json() for b in result]


def test_kept_replays_are_extended_and_match_a_full_replay() -> None:
    replays, loads = Replays(), Loads()
    for size in (1, 2, 4):
        assert batches(replays, log(size), loads) == full_replay(log(size))
    assert loads.count == 1  # only the first replayed from scratch


def test_an_empty_log_needs_no_replay() -> None:
    loads = Loads()
    assert batches(Replays(), [], loads) == []
    assert loads.count == 0


def test_a_checked_step_isnt_kept() -> None:
    replays, loads = Replays(), Loads()
    batches(replays, log(1), loads)
    extra = event_json(Commit(1, 2, 2, 2, PriorWinners.EXCLUDE, 50))  # beacon round too early
    with pytest.raises(ReplayError):
        batches(replays, [*log(1), extra], loads, keep=False)
    batches(replays, [*log(1), *log(2)[2:3]], loads, keep=False)
    assert batches(replays, log(2), loads) == full_replay(log(2))
    assert loads.count == 1  # the kept replay was untouched by both checks


def test_a_prefix_or_a_different_ending_is_served_from_the_kept_replays() -> None:
    replays, loads = Replays(), Loads()
    batches(replays, log(3), loads)
    assert batches(replays, log(2), loads) == full_replay(log(2))  # an earlier batch's result
    other = log(3)
    other[-1] = event_json(Reveal(1, 3, b"\x09" * 32))
    assert batches(replays, other, loads) == full_replay(other)  # from the replay before it
    assert batches(replays, log(3), loads) == full_replay(log(3))
    assert loads.count == 1


def test_preparing_keeps_a_replay_of_an_empty_log() -> None:
    replays, loads = Replays(), Loads()
    assert batches(replays, [], loads, prepare=True) == []
    assert batches(replays, log(1)[:1], loads, keep=False)[0]["status"] == "COMMITTED"
    assert loads.count == 1  # the checked commit didn't start from scratch


def test_only_the_most_recent_events_are_kept() -> None:
    replays, loads = Replays(size=2), Loads()
    events = [uuid.uuid4() for _ in range(3)]
    for event in events:
        asyncio.run(replays.batches(event, log(1), loads))
    asyncio.run(replays.batches(events[0], log(1), loads))  # evicted: from scratch again
    asyncio.run(replays.batches(events[2], log(1), loads))  # still kept
    assert loads.count == 4
