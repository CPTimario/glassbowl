"""What of an event's draw log is public, and from when.

The publishing rule: a round's settings and every commitment are public as soon as they're logged.
A batch's reveal, redraws and void are public at once in a live round; in a round with live view
off, only once the round has all its winners, and then all together. Publication never goes back:
a record published when a live-off round ended stays public even if a later void reopens the round.

Everything is a pure function of the log, so it's the same on every server and every request. Each
record gets ``published_at``, the ``seq`` of the record whose arrival made it public (its own seq
for most). The event's public **version** is the latest such seq; the public view as of version
``v`` shows exactly the records with ``published_at <= v``, so it never changes once ``v`` exists.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

ROUND_CONFIGURED = "round.configured"
DRAW_PREFIX = "draw."


@dataclass(frozen=True)
class LogRecord:
    seq: int
    type: str
    payload: Mapping[str, Any]


@dataclass(frozen=True)
class RoundRule:
    winners: int
    live_view: bool


@dataclass
class Commitment:
    """One commitment and the records about it, in log order."""

    index: int
    """Its position among the event's commitments: the engine's batch order."""
    round: int
    batch: int
    batch_size: int
    records: list[int] = field(default_factory=list)
    revealed: bool = False
    voided: bool = False


@dataclass
class Publication:
    published_at: dict[int, int]
    """For each public record's seq, the seq at which it became public."""
    commitments: list[Commitment]
    about: dict[int, Commitment]
    """The commitment each draw record is about."""
    rounds: dict[int, int]
    """For each ``round.configured`` record's seq, its round number."""

    @property
    def version(self) -> int:
        return max(self.published_at.values(), default=0)

    def is_public(self, seq: int, version: int | None = None) -> bool:
        at = self.published_at.get(seq)
        return at is not None and at <= (self.version if version is None else version)

    def latest_public(self, commitment: Commitment, version: int) -> int | None:
        """The last record about ``commitment`` that is public as of ``version``."""
        public = [s for s in commitment.records if self.is_public(s, version)]
        return public[-1] if public else None


def publish(records: Iterable[LogRecord], rules: Mapping[int, RoundRule]) -> Publication:
    """Work out publication over an event's log; ``rules`` are its rounds' current settings."""
    published_at: dict[int, int] = {}
    commitments: list[Commitment] = []
    about: dict[int, Commitment] = {}
    rounds: dict[int, int] = {}
    current: dict[tuple[int, int], Commitment] = {}
    held: dict[int, list[int]] = {}  # live-off records waiting for their round to end

    for record in records:
        if record.type == ROUND_CONFIGURED:
            rounds[record.seq] = int(record.payload["round"])
            published_at[record.seq] = record.seq
            continue
        if not record.type.startswith(DRAW_PREFIX):
            continue
        event = record.payload["event"]
        key = (int(event["round"]), int(event["batch"]))
        if event["type"] == "commit":
            commitment = Commitment(len(commitments), *key, int(event["batchSize"]))
            commitments.append(commitment)
            current[key] = commitment
            published_at[record.seq] = record.seq
        else:
            commitment = current[key]
            commitment.revealed |= event["type"] == "reveal"
            commitment.voided |= event["type"] == "void"
            rule = rules[commitment.round]
            if rule.live_view:
                published_at[record.seq] = record.seq
            else:
                held.setdefault(commitment.round, []).append(record.seq)
        commitment.records.append(record.seq)
        about[record.seq] = commitment

        number = commitment.round
        rule = rules[number]
        drawn = sum(
            c.batch_size for c in commitments if c.round == number and c.revealed and not c.voided
        )
        if not rule.live_view and drawn >= rule.winners:
            for seq in held.pop(number, []):
                published_at[seq] = record.seq
    return Publication(published_at, commitments, about, rounds)
