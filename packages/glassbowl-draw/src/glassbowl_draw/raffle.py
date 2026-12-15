"""Batch commitments and the replay of a whole raffle from its event log.

Replay is how the server builds each commitment and how a verifier checks a published raffle:
both feed the same frozen entry list and the same events in, and must get the same pools, roots,
commitments and winners out.

Events, in log order:

- ``commit``: commit to batch ``k`` of round ``R`` against a future drand round.
- ``reveal``: the drand round's randomness is out; the batch's winners follow.
- ``redraw``: replace one winner of the latest batch with its next alternate.
- ``disqualify``: remove an entry from the pool for the rest of a round.
- ``void``: cancel the most recent batch that isn't voided yet. Its winners and replacements
  stop counting. Voiding a whole round means voiding its batches from the last one back.

Pool rules: the pool for a batch is the frozen list in order, minus the round's winners and
replaced entries so far, minus entries disqualified for the round, and, when the round's
``priorWinners`` is ``EXCLUDE``, minus the final winners of earlier rounds. Voided batches count
for nothing. Every commitment, voided or not, is chained through ``prevCommitmentHash``.
"""

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from glassbowl_draw.canonical import CanonicalValue, canonical_json
from glassbowl_draw.merkle import entry_leaf, merkle_root
from glassbowl_draw.sampling import first_positions
from glassbowl_draw.seed import HASH_SIZE, derive_seed

GENESIS_HASH = bytes(HASH_SIZE)


class PriorWinners(StrEnum):
    EXCLUDE = "EXCLUDE"
    INCLUDE = "INCLUDE"


class BatchStatus(StrEnum):
    COMMITTED = "COMMITTED"
    REVEALED = "REVEALED"
    VOIDED = "VOIDED"


class ErrorCode(StrEnum):
    INVALID_EVENT = "INVALID_EVENT"
    OUT_OF_SEQUENCE = "OUT_OF_SEQUENCE"
    BEACON_ROUND_NOT_LATER = "BEACON_ROUND_NOT_LATER"
    INCONSISTENT_ROUND_SETTINGS = "INCONSISTENT_ROUND_SETTINGS"
    POOL_TOO_SMALL = "POOL_TOO_SMALL"
    UNKNOWN_ENTRY = "UNKNOWN_ENTRY"
    NOT_A_WINNER = "NOT_A_WINNER"
    ALREADY_WON = "ALREADY_WON"
    ALTERNATES_EXHAUSTED = "ALTERNATES_EXHAUSTED"


class ReplayError(ValueError):
    """An event that the raffle's history doesn't allow. ``event_index`` is 0-based."""

    def __init__(self, code: ErrorCode, message: str, event_index: int | None = None) -> None:
        where = f"event {event_index}: " if event_index is not None else ""
        super().__init__(f"{where}{code}: {message}")
        self.code = code
        self.event_index = event_index


# --- inputs -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    id: str
    private: Mapping[str, str]


@dataclass(frozen=True)
class Commit:
    round: int
    batch: int
    batch_size: int
    alternates: int
    prior_winners: PriorWinners
    beacon_round: int


@dataclass(frozen=True)
class Reveal:
    round: int
    batch: int
    beacon_randomness: bytes


@dataclass(frozen=True)
class Redraw:
    round: int
    batch: int
    entry_id: str
    reason: str


@dataclass(frozen=True)
class Disqualify:
    round: int
    entry_id: str
    reason: str


@dataclass(frozen=True)
class Void:
    round: int
    batch: int
    reason: str


type Event = Commit | Reveal | Redraw | Disqualify | Void


def parse_event(data: Mapping[str, Any]) -> Event:
    """Build an event from its JSON form (camelCase keys, a ``type`` field)."""
    try:
        match data["type"]:
            case "commit":
                batch_size = int(data["batchSize"])
                return Commit(
                    round=int(data["round"]),
                    batch=int(data["batch"]),
                    batch_size=batch_size,
                    alternates=int(data.get("alternates", batch_size)),
                    prior_winners=PriorWinners(data.get("priorWinners", PriorWinners.EXCLUDE)),
                    beacon_round=int(data["beaconRound"]),
                )
            case "reveal":
                return Reveal(
                    int(data["round"]), int(data["batch"]), bytes.fromhex(data["beaconRandomness"])
                )
            case "redraw":
                return Redraw(
                    int(data["round"]), int(data["batch"]), data["entryId"], data["reason"]
                )
            case "disqualify":
                return Disqualify(int(data["round"]), data["entryId"], data["reason"])
            case "void":
                return Void(int(data["round"]), int(data["batch"]), data["reason"])
            case other:
                raise ReplayError(ErrorCode.INVALID_EVENT, f"unknown event type {other!r}")
    except (KeyError, ValueError, TypeError) as error:
        if isinstance(error, ReplayError):
            raise
        raise ReplayError(ErrorCode.INVALID_EVENT, f"malformed event {dict(data)!r}") from error


# --- outputs ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Replacement:
    entry_id: str
    replaced_by: str
    reason: str


@dataclass
class Batch:
    round: int
    batch: int
    prior_winners: PriorWinners
    pool: list[str]
    commitment: dict[str, CanonicalValue]
    commitment_hash: bytes
    status: BatchStatus = BatchStatus.COMMITTED
    sequence: list[str] = field(default_factory=list)
    winners: list[str] = field(default_factory=list)
    replacements: list[Replacement] = field(default_factory=list)
    void_reason: str | None = None

    @property
    def batch_size(self) -> int:
        size = self.commitment["batchSize"]
        assert isinstance(size, int)
        return size

    @property
    def counts(self) -> bool:
        return self.status is not BatchStatus.VOIDED

    def to_json(self) -> dict[str, Any]:
        return {
            "round": self.round,
            "batch": self.batch,
            "status": str(self.status),
            "pool": self.pool,
            "commitment": self.commitment,
            "commitmentHash": self.commitment_hash.hex(),
            "sequence": self.sequence,
            "winners": self.winners,
            "replacements": [
                {"entryId": r.entry_id, "replacedBy": r.replaced_by, "reason": r.reason}
                for r in self.replacements
            ],
            "voidReason": self.void_reason,
        }


def commitment_hash(commitment: Mapping[str, CanonicalValue]) -> bytes:
    """SHA-256 of the commitment's canonical JSON."""
    return hashlib.sha256(canonical_json(commitment)).digest()


# --- replay -------------------------------------------------------------------------------


def replay(raffle_id: str, entries: Sequence[Entry], events: Iterable[Event]) -> list[Batch]:
    """Replay ``events`` over the frozen ``entries`` and return every batch, in commit order."""
    raffle = _Raffle(raffle_id, entries)
    for index, event in enumerate(events):
        try:
            raffle.apply(event)
        except ReplayError as error:
            raise ReplayError(error.code, str(error), index) from None
    return raffle.batches


class _Raffle:
    def __init__(self, raffle_id: str, entries: Sequence[Entry]) -> None:
        ids = [entry.id for entry in entries]
        if len(set(ids)) != len(ids):
            raise ValueError("entry IDs must be unique")
        self.raffle_id = raffle_id
        self.entries = list(entries)
        self.leaves = {entry.id: entry_leaf(entry.id, entry.private) for entry in entries}
        self.batches: list[Batch] = []
        self.disqualified: dict[int, set[str]] = {}

    def apply(self, event: Event) -> None:
        match event:
            case Commit():
                self._commit(event)
            case Reveal():
                self._reveal(event)
            case Redraw():
                self._redraw(event)
            case Disqualify():
                self._disqualify(event)
            case Void():
                self._void(event)

    # -- state helpers

    def _counting(self) -> list[Batch]:
        return [b for b in self.batches if b.counts]

    def _current_round(self) -> int:
        return max((b.round for b in self._counting()), default=0)

    def _taken_in_round(self, round_: int) -> set[str]:
        taken: set[str] = set()
        for b in self._counting():
            if b.round == round_:
                taken.update(b.winners)
                taken.update(r.entry_id for r in b.replacements)
        return taken

    def _pool_for(self, round_: int, prior_winners: PriorWinners) -> list[str]:
        excluded = self._taken_in_round(round_) | self.disqualified.get(round_, set())
        if prior_winners is PriorWinners.EXCLUDE:
            for b in self._counting():
                if b.round < round_:
                    excluded.update(b.winners)
        return [entry.id for entry in self.entries if entry.id not in excluded]

    def _latest(self, round_: int, batch: int, *, counting_only: bool = False) -> Batch:
        candidates = self._counting() if counting_only else self.batches
        if not candidates or (candidates[-1].round, candidates[-1].batch) != (round_, batch):
            raise ReplayError(
                ErrorCode.OUT_OF_SEQUENCE, f"round {round_} batch {batch} is not the latest batch"
            )
        return candidates[-1]

    # -- events

    def _commit(self, event: Commit) -> None:
        if self.batches and self.batches[-1].status is BatchStatus.COMMITTED:
            raise ReplayError(
                ErrorCode.OUT_OF_SEQUENCE, "the previous batch must be revealed or voided first"
            )
        if event.batch_size < 1 or event.alternates < 0:
            raise ReplayError(ErrorCode.INVALID_EVENT, "batchSize must be ≥ 1, alternates ≥ 0")

        current = self._current_round()
        in_current = sum(1 for b in self._counting() if b.round == current)
        allowed = {(current, in_current + 1), (current + 1, 1)} if current else {(1, 1)}
        if (event.round, event.batch) not in allowed:
            raise ReplayError(
                ErrorCode.OUT_OF_SEQUENCE,
                f"expected one of {sorted(allowed)}, got ({event.round}, {event.batch})",
            )
        for b in self._counting():
            if b.round == event.round and b.prior_winners is not event.prior_winners:
                raise ReplayError(
                    ErrorCode.INCONSISTENT_ROUND_SETTINGS,
                    f"round {event.round} already uses priorWinners {b.prior_winners}",
                )
        if self.batches:
            previous_round = self.batches[-1].commitment["beaconRound"]
            assert isinstance(previous_round, int)
            if event.beacon_round <= previous_round:
                raise ReplayError(
                    ErrorCode.BEACON_ROUND_NOT_LATER,
                    f"beacon round {event.beacon_round} is not after {previous_round}",
                )

        pool = self._pool_for(event.round, event.prior_winners)
        if len(pool) < event.batch_size:
            raise ReplayError(
                ErrorCode.POOL_TOO_SMALL,
                f"{len(pool)} eligible entries for a batch of {event.batch_size}",
            )
        previous_hash = self.batches[-1].commitment_hash if self.batches else GENESIS_HASH
        commitment: dict[str, CanonicalValue] = {
            "raffleId": self.raffle_id,
            "round": event.round,
            "batch": event.batch,
            "poolRoot": merkle_root([self.leaves[entry_id] for entry_id in pool]).hex(),
            "poolSize": len(pool),
            "batchSize": event.batch_size,
            "alternates": event.alternates,
            "priorWinners": str(event.prior_winners),
            "beaconRound": event.beacon_round,
            "prevCommitmentHash": previous_hash.hex(),
        }
        self.batches.append(
            Batch(
                round=event.round,
                batch=event.batch,
                prior_winners=event.prior_winners,
                pool=pool,
                commitment=commitment,
                commitment_hash=commitment_hash(commitment),
            )
        )

    def _reveal(self, event: Reveal) -> None:
        batch = self._latest(event.round, event.batch)
        if batch.status is not BatchStatus.COMMITTED:
            raise ReplayError(ErrorCode.OUT_OF_SEQUENCE, "the batch is not awaiting its beacon")
        if len(event.beacon_randomness) != HASH_SIZE:
            raise ReplayError(ErrorCode.INVALID_EVENT, "beacon randomness must be 32 bytes")
        alternates = batch.commitment["alternates"]
        assert isinstance(alternates, int)
        length = min(len(batch.pool), batch.batch_size + alternates)
        seed = derive_seed(event.beacon_randomness, batch.commitment_hash)
        batch.sequence = [batch.pool[i] for i in first_positions(seed, len(batch.pool), length)]
        batch.winners = batch.sequence[: batch.batch_size]
        batch.status = BatchStatus.REVEALED

    def _redraw(self, event: Redraw) -> None:
        batch = self._latest(event.round, event.batch)
        if batch.status is not BatchStatus.REVEALED:
            raise ReplayError(ErrorCode.OUT_OF_SEQUENCE, "only a revealed batch can be redrawn")
        if event.entry_id not in batch.winners:
            raise ReplayError(ErrorCode.NOT_A_WINNER, f"{event.entry_id} is not a winner")
        next_position = batch.batch_size + len(batch.replacements)
        if next_position >= len(batch.sequence):
            raise ReplayError(
                ErrorCode.ALTERNATES_EXHAUSTED, "no alternates left: void the batch instead"
            )
        replacement = batch.sequence[next_position]
        batch.winners[batch.winners.index(event.entry_id)] = replacement
        batch.replacements.append(Replacement(event.entry_id, replacement, event.reason))

    def _disqualify(self, event: Disqualify) -> None:
        if event.entry_id not in self.leaves:
            raise ReplayError(ErrorCode.UNKNOWN_ENTRY, f"no entry {event.entry_id!r}")
        if event.round < self._current_round():
            raise ReplayError(ErrorCode.OUT_OF_SEQUENCE, f"round {event.round} is over")
        if any(event.entry_id in b.winners for b in self._counting() if b.round == event.round):
            raise ReplayError(
                ErrorCode.ALREADY_WON, f"{event.entry_id} already won: redraw it instead"
            )
        self.disqualified.setdefault(event.round, set()).add(event.entry_id)

    def _void(self, event: Void) -> None:
        batch = self._latest(event.round, event.batch, counting_only=True)
        batch.status = BatchStatus.VOIDED
        batch.void_reason = event.reason
