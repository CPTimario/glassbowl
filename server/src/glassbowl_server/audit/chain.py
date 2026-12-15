"""The audit chain format: how a record is hashed and how a chain is verified. Pure functions.

Each event's log is a chain. Record ``n`` (``seq`` from 1) is hashed as::

    hash_n = SHA-256(prevHash ‖ JCS({"eventId", "seq", "type", "at", "payload"}))

where ``prevHash`` is ``hash_{n-1}``, or 32 zero bytes for the first record, ``JCS`` is the
canonical JSON of ``glassbowl_draw.canonical`` (strings, booleans and safe integers only) and ``at``
is the UTC time as ``YYYY-MM-DDTHH:MM:SS.ffffffZ``. Changing any field of any record, or removing,
inserting or reordering records, breaks every hash from that point on.

What the chain alone can't show is records cut off the end, or a whole chain rewritten: both still
link up. Those are caught only against a head published earlier (on the presenter window, the
audit page or an exported bundle), which is why ``verify_chain`` takes an expected head.
"""

import hashlib
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from glassbowl_draw.canonical import CanonicalJSONError, CanonicalValue, canonical_json

GENESIS_HASH = bytes(32)


def format_time(at: datetime) -> str:
    if at.tzinfo is None:
        raise ValueError("audit times must be timezone-aware")
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class AuditRecord:
    event_id: uuid.UUID
    seq: int
    type: str
    at: datetime
    payload: Mapping[str, CanonicalValue]
    prev_hash: bytes
    hash: bytes

    def body(self) -> dict[str, CanonicalValue]:
        """The hashed part of the record, as the JSON object that is canonicalised."""
        return record_body(self.event_id, self.seq, self.type, self.at, self.payload)


def record_body(
    event_id: uuid.UUID, seq: int, type_: str, at: datetime, payload: Mapping[str, CanonicalValue]
) -> dict[str, CanonicalValue]:
    return {
        "eventId": str(event_id),
        "seq": seq,
        "type": type_,
        "at": format_time(at),
        "payload": dict(payload),
    }


def chain_hash(prev_hash: bytes, body: Mapping[str, CanonicalValue]) -> bytes:
    if len(prev_hash) != len(GENESIS_HASH):
        raise ValueError("prevHash must be 32 bytes")
    return hashlib.sha256(prev_hash + canonical_json(body)).digest()


class ChainBrokenError(Exception):
    """The chain doesn't verify. ``seq`` is the first record that fails."""

    def __init__(self, seq: int, reason: str) -> None:
        super().__init__(f"audit record {seq}: {reason}")
        self.seq = seq
        self.reason = reason


@dataclass(frozen=True)
class Head:
    """A chain's position: the number of records and the last hash (genesis when empty)."""

    seq: int
    hash: bytes


def verify_chain(
    event_id: uuid.UUID, records: Iterable[AuditRecord], *, published: Head | None = None
) -> Head:
    """Check a whole chain, in order, and return its head.

    Raises ``ChainBrokenError`` at the first record that is out of sequence, belongs to another
    event, doesn't link to the previous hash, or whose hash doesn't match its contents (including
    contents that no longer canonicalise). With ``published``, a head shown earlier, the chain
    must also still contain that exact record, which catches a cut-off tail or a rewritten chain.
    """
    head = Head(0, GENESIS_HASH)
    seen_published = published is None or published.seq == 0
    for expected_seq, record in enumerate(records, start=1):
        if record.seq != expected_seq:
            raise ChainBrokenError(
                expected_seq, f"found seq {record.seq} where {expected_seq} belongs"
            )
        if record.event_id != event_id:
            raise ChainBrokenError(record.seq, "belongs to another event")
        if record.prev_hash != head.hash:
            raise ChainBrokenError(record.seq, "prevHash doesn't match the previous record's hash")
        try:
            computed = chain_hash(record.prev_hash, record.body())
        except (CanonicalJSONError, ValueError) as error:
            raise ChainBrokenError(record.seq, f"contents aren't valid: {error}") from None
        if computed != record.hash:
            raise ChainBrokenError(record.seq, "hash doesn't match the record's contents")
        head = Head(record.seq, record.hash)
        if published is not None and record.seq == published.seq:
            if record.hash != published.hash:
                raise ChainBrokenError(record.seq, "differs from the published head")
            seen_published = True
    if not seen_published:
        assert published is not None
        raise ChainBrokenError(published.seq, "the published head is missing: records were cut")
    return head
