"""Live updates: the public version, index and per-batch results, and the console's stream.

Public views need no account: the projector and audience phones poll the version, and when it
moves they fetch the index for that version and any result URLs they haven't seen. Indexes and
results are fixed once they exist (see ``live/publication.py``), so they're cached for good.
They hold entry IDs only, never labels: labels are private columns.
"""

import asyncio
import json
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable, Hashable, Mapping
from dataclasses import dataclass
from typing import Any, cast

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from glassbowl_draw.raffle import Batch
from glassbowl_server import plans
from glassbowl_server.audit.chain import AuditRecord, format_time
from glassbowl_server.draws.replays import Replays
from glassbowl_server.errors import NotFoundError
from glassbowl_server.live.broker import Broker
from glassbowl_server.live.publication import (
    DRAW_PREFIX,
    ROUND_CONFIGURED,
    Commitment,
    LogRecord,
    Publication,
    RoundRule,
    publish,
)
from glassbowl_server.models import Event
from glassbowl_server.repositories.audit import AuditRepository
from glassbowl_server.repositories.draws import RoundRepository
from glassbowl_server.repositories.entries import EntryRepository
from glassbowl_server.repositories.logos import LogoRepository

PUBLIC_PREFIX = "/public/events"
FROZEN = "entries.frozen"


def logo_url(event_id: uuid.UUID, digest: bytes) -> str:
    """Where anyone can load the logo: a new logo is a new URL, so each is cached for good."""
    return f"{PUBLIC_PREFIX}/{event_id}/logo/{digest.hex()}"


def index_url(event_id: uuid.UUID, version: int) -> str:
    return f"{PUBLIC_PREFIX}/{event_id}/versions/{version}"


def result_url(event_id: uuid.UUID, seq: int) -> str:
    return f"{PUBLIC_PREFIX}/{event_id}/results/{seq}"


class SingleFlight[T]:
    """At most one computation per key at a time: callers that arrive while one runs share its
    result. When the version moves, every phone asks for the same new result at once."""

    def __init__(self) -> None:
        self._running: dict[Hashable, asyncio.Future[T]] = {}

    async def run(self, key: Hashable, compute: Callable[[], Awaitable[T]]) -> T:
        running = self._running.get(key)
        if running is not None:
            try:
                return await asyncio.shield(running)
            except asyncio.CancelledError:
                if running.cancelled():  # its caller went away, not ours: compute it ourselves
                    return await self.run(key, compute)
                raise
        future: asyncio.Future[T] = asyncio.get_running_loop().create_future()
        future.add_done_callback(lambda f: f.cancelled() or f.exception())  # no "never retrieved"
        self._running[key] = future
        try:
            value = await compute()
        except asyncio.CancelledError:
            future.cancel()
            raise
        except Exception as error:
            future.set_exception(error)
            raise
        else:
            future.set_result(value)
            return value
        finally:
            del self._running[key]


class VersionCache:
    """Each event's public version, held for ``ttl`` seconds: polling clients cost at most one
    query per event per ``ttl``, and none at all once they stop."""

    def __init__(self, ttl: float) -> None:
        self.ttl = ttl
        self._versions: dict[uuid.UUID, tuple[float, int]] = {}
        self.flights: SingleFlight[int] = SingleFlight()

    def get(self, event_id: uuid.UUID) -> int | None:
        held = self._versions.get(event_id)
        if held is None or held[0] <= time.monotonic():
            return None
        return held[1]

    def put(self, event_id: uuid.UUID, version: int) -> None:
        if self.ttl > 0:
            self._versions[event_id] = (time.monotonic() + self.ttl, version)


class ResultCache[V]:
    """Rendered public views, least recently used first out. They never change, so the only
    limit is memory."""

    def __init__(self, size: int = 256) -> None:
        self.size = size
        self._results: OrderedDict[tuple[uuid.UUID, int], V] = OrderedDict()
        self.flights: SingleFlight[V] = SingleFlight()

    def get(self, key: tuple[uuid.UUID, int]) -> V | None:
        if key in self._results:
            self._results.move_to_end(key)
        return self._results.get(key)

    def put(self, key: tuple[uuid.UUID, int], value: V) -> None:
        self._results[key] = value
        if len(self._results) > self.size:
            self._results.popitem(last=False)

    def clear(self) -> None:
        self._results.clear()


@dataclass(frozen=True)
class _PublicLog:
    publication: Publication
    records: dict[int, AuditRecord]


def stable_json(value: Any) -> bytes:
    """The same bytes for the same value, on any server version: sorted keys, no spaces, UTF-8.
    Not the canonical JSON of hashed data, which has no ``null``."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _payload(record: AuditRecord) -> dict[str, Any]:
    return cast(dict[str, Any], record.payload)


def beacon_json(
    commitment: Commitment, records: Mapping[int, AuditRecord], upto: int
) -> dict[str, Any] | None:
    """The beacon a commitment was revealed with, as logged by ``upto``: round, randomness and
    drand's signature, which anyone can check against drand's public key."""
    for seq in commitment.records:
        if seq <= upto and records[seq].type == "draw.reveal":
            reveal = _payload(records[seq])
            return {**reveal["beacon"], "randomness": reveal["event"]["beaconRandomness"]}
    return None


def batch_json(batch: Batch, beacon: dict[str, Any] | None) -> dict[str, Any]:
    """A batch for public views: no pool or sequence, just what was committed and drawn."""
    return {
        "round": batch.round,
        "batch": batch.batch,
        "status": str(batch.status),
        "commitment": dict(batch.commitment),
        "commitmentHash": batch.commitment_hash.hex(),
        "beacon": beacon,
        "winners": batch.winners,
        "replacements": [
            {"entryId": r.entry_id, "replacedBy": r.replaced_by, "reason": r.reason}
            for r in batch.replacements
        ],
        "voidReason": batch.void_reason,
    }


def _status(commitment: Commitment, records: Mapping[int, AuditRecord], upto: int) -> str:
    kinds = {_payload(records[s])["event"]["type"] for s in commitment.records if s <= upto}
    if "void" in kinds:
        return "VOIDED"
    return "REVEALED" if "reveal" in kinds else "COMMITTED"


class LiveService:
    def __init__(
        self,
        session: AsyncSession,
        versions: VersionCache,
        results: ResultCache[bytes],
        replays: Replays,
    ) -> None:
        self.session = session
        self.versions = versions
        self.results = results
        self.replays = replays

    async def version(self, event_id: uuid.UUID) -> int:
        cached = self.versions.get(event_id)
        if cached is not None:
            return cached
        return await self.versions.flights.run(event_id, lambda: self._read_version(event_id))

    async def _read_version(self, event_id: uuid.UUID) -> int:
        version = (await self._log(event_id)).publication.version
        self.versions.put(event_id, version)
        return version

    async def index(self, event_id: uuid.UUID, version: int) -> bytes:
        """The public state as of ``version``: round settings and each batch's latest result."""
        log = await self._log(event_id)
        publication = log.publication
        if not 0 <= version <= publication.version:
            raise NotFoundError(f"there's no version {version} yet")
        rounds: dict[int, dict[str, Any]] = {}
        for seq, number in publication.rounds.items():
            if publication.is_public(seq, version):
                rounds[number] = _payload(log.records[seq])
        batches = []
        for commitment in publication.commitments:
            latest = publication.latest_public(commitment, version)
            if latest is None:
                continue
            batches.append(
                {
                    "round": commitment.round,
                    "batch": commitment.batch,
                    "status": _status(commitment, log.records, latest),
                    "result": result_url(event_id, latest),
                }
            )
        body = {
            "event": str(event_id),
            "version": version,
            "rounds": [rounds[n] for n in sorted(rounds)],
            "batches": batches,
        }
        return stable_json(body)

    async def about(self, event_id: uuid.UUID) -> dict[str, Any]:
        """What the audit page says about the event: its name, day and organiser (all shown
        publicly, as the organiser was told when entering them), and the frozen list's size,
        fingerprint and when it was locked in. One row and one record: cheap, and cached briefly
        by the browser and Cloudflare."""
        event = await self.session.get(Event, event_id)
        if event is None:
            raise NotFoundError("there's no such event")
        entries = None
        frozen = await AuditRepository(self.session, event_id).records(types=(FROZEN,))
        if frozen and event.frozen_at is not None:
            entries = {
                "count": frozen[-1].payload["count"],
                "poolRoot": frozen[-1].payload["poolRoot"],
                "frozenAt": format_time(event.frozen_at),
            }
        shows_logo = plans.event_limits(event).logo
        digest = await LogoRepository(self.session, event_id).digest() if shows_logo else None
        return {
            "event": str(event_id),
            "name": event.name,
            "date": event.date.isoformat() if event.date else None,
            "timeZone": event.time_zone,
            "organiser": event.organiser,
            "entries": entries,
            # The presenter shows the organiser's logo on a paid plan, else the Glassbowl badge.
            "logo": logo_url(event_id, digest) if digest else None,
            "badge": not shows_logo,
        }

    async def result(self, event_id: uuid.UUID, seq: int) -> bytes:
        """The batch a draw record is about, as it stood once that record was logged."""
        cached = self.results.get((event_id, seq))
        if cached is not None:
            return cached
        return await self.results.flights.run(
            (event_id, seq), lambda: self._render_result(event_id, seq)
        )

    async def _render_result(self, event_id: uuid.UUID, seq: int) -> bytes:
        log = await self._log(event_id)
        commitment = log.publication.about.get(seq)
        if commitment is None or not log.publication.is_public(seq):
            raise NotFoundError(f"there's no public result {seq}")
        events = [
            _payload(r)["event"]
            for s, r in log.records.items()
            if s <= seq and r.type.startswith(DRAW_PREFIX)
        ]
        entries = EntryRepository(self.session, event_id)
        batches = await self.replays.batches(event_id, events, entries.for_replay)
        beacon = beacon_json(commitment, log.records, seq)
        body = stable_json(
            {"event": str(event_id), "seq": seq, **batch_json(batches[commitment.index], beacon)}
        )
        self.results.put((event_id, seq), body)
        return body

    async def _log(self, event_id: uuid.UUID) -> _PublicLog:
        if await self.session.get(Event, event_id) is None:
            raise NotFoundError("there's no such event")
        audit = AuditRepository(self.session, event_id)
        records = await audit.records(types=(ROUND_CONFIGURED,), prefixes=(DRAW_PREFIX,))
        rounds = await RoundRepository(self.session, event_id).all()
        rules = {r.number: RoundRule(r.winners, r.live_view) for r in rounds}
        publication = publish((LogRecord(r.seq, r.type, r.payload) for r in records), rules)
        return _PublicLog(publication, {r.seq: r for r in records})


async def stream_records(
    sessionmaker: async_sessionmaker[AsyncSession],
    broker: Broker,
    event_id: uuid.UUID,
    after: int | None,
) -> AsyncIterator[AuditRecord]:
    """The event's audit records after seq ``after`` (from now, if ``None``), in order, as they
    are committed. Ends if the LISTEN connection drops; the client resumes from its last seq.

    Each read uses a short session of its own, so an idle stream holds no database connection
    from the pool (the LISTEN connection is the broker's)."""
    async with broker.subscribe(event_id) as queue:  # before reading, so nothing slips past
        if after is None:
            async with sessionmaker() as session:
                head = await AuditRepository(session, event_id).head()
            after = head.seq if head else 0
        while True:
            async with sessionmaker() as session:
                records = await AuditRepository(session, event_id).records(after=after)
            for record in records:
                yield record
                after = record.seq
            if await queue.get() is None:
                return
            while not queue.empty():  # several notifications, one read
                if queue.get_nowait() is None:
                    return
