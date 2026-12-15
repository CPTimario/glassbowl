"""The draw log: draw events kept in the audit chain, and replaying them with the draw engine.

Commit, reveal, redraw and void records (types ``draw.commit``, ``draw.reveal``, ``draw.redraw``,
``draw.void``) carry the engine's own event JSON under ``"event"``, so an event's batches are
always ``glassbowl_draw.raffle.replay_json`` over those records: the server and any verifier run
the same code on the same log. The raffle ID in commitments is the event's UUID.
"""

import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from glassbowl_draw.canonical import CanonicalValue
from glassbowl_draw.raffle import Batch, Commit, Entry, Event, Redraw, Reveal, Void, replay_json
from glassbowl_server.repositories.audit import AuditRepository
from glassbowl_server.repositories.entries import ReplayRow

DRAW_PREFIX = "draw."


def event_json(event: Event) -> dict[str, CanonicalValue]:
    """An engine event in the JSON form ``glassbowl_draw.raffle.parse_event`` reads."""
    match event:
        case Commit():
            return {
                "type": "commit",
                "round": event.round,
                "batch": event.batch,
                "batchSize": event.batch_size,
                "alternates": event.alternates,
                "priorWinners": str(event.prior_winners),
                "beaconRound": event.beacon_round,
            }
        case Reveal():
            return {
                "type": "reveal",
                "round": event.round,
                "batch": event.batch,
                "beaconRandomness": event.beacon_randomness.hex(),
            }
        case Redraw():
            return {
                "type": "redraw",
                "round": event.round,
                "batch": event.batch,
                "entryId": event.entry_id,
                "reason": event.reason,
            }
        case Void():
            return {
                "type": "void",
                "round": event.round,
                "batch": event.batch,
                "reason": event.reason,
            }
    raise NotImplementedError(f"{type(event).__name__} isn't logged by this server yet")


def replay_entries(rows: Sequence[ReplayRow]) -> list[Entry]:
    """The frozen list as the engine needs it, from the stored hashes (private columns may be
    gone under the retention rule)."""
    return [Entry(row.public_id, private_hash=row.private_hash) for row in rows]


async def draw_events(audit: AuditRepository) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for record in await audit.records(prefixes=(DRAW_PREFIX,)):
        if record.type.startswith(DRAW_PREFIX):
            event = record.payload["event"]
            assert isinstance(event, Mapping)
            events.append(dict(event))
    return events


def replay_draws(
    event_id: uuid.UUID, entries: list[Entry], events: list[dict[str, Any]]
) -> list[Batch]:
    return replay_json(str(event_id), entries, events)
