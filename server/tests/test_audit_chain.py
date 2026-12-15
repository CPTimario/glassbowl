"""The chain format and its verification, without a database."""

import dataclasses
import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from glassbowl_draw.canonical import CanonicalJSONError, CanonicalValue
from glassbowl_server.audit.chain import (
    GENESIS_HASH,
    AuditRecord,
    ChainBrokenError,
    Head,
    chain_hash,
    record_body,
    verify_chain,
)

EVENT = uuid.UUID("00000000-0000-4000-8000-000000000001")
START = datetime(2027, 4, 1, 9, 0, tzinfo=UTC)


def _chain(*payloads: dict[str, CanonicalValue]) -> list[AuditRecord]:
    records: list[AuditRecord] = []
    prev = GENESIS_HASH
    for seq, payload in enumerate(payloads, start=1):
        at = START + timedelta(seconds=seq)
        hash_ = chain_hash(prev, record_body(EVENT, seq, "note", at, payload))
        records.append(AuditRecord(EVENT, seq, "note", at, payload, prev, hash_))
        prev = hash_
    return records


def _rehash(record: AuditRecord) -> AuditRecord:
    return dataclasses.replace(record, hash=chain_hash(record.prev_hash, record.body()))


CHAIN = _chain({"n": 1}, {"n": 2}, {"n": 3})


def test_a_known_record_hashes_to_a_fixed_value() -> None:
    body = record_body(EVENT, 1, "event.created", START, {"name": "Fair", "big": 2**53 - 1})
    canonical = (
        '{"at":"2027-04-01T09:00:00.000000Z","eventId":"00000000-0000-4000-8000-000000000001",'
        '"payload":{"big":9007199254740991,"name":"Fair"},"seq":1,"type":"event.created"}'
    )
    expected = hashlib.sha256(bytes(32) + canonical.encode()).digest()
    assert chain_hash(GENESIS_HASH, body) == expected


def test_an_intact_chain_verifies_to_its_head() -> None:
    assert verify_chain(EVENT, CHAIN) == Head(3, CHAIN[-1].hash)
    assert verify_chain(EVENT, []) == Head(0, GENESIS_HASH)


def test_a_chain_that_grew_since_a_published_head_verifies() -> None:
    assert verify_chain(EVENT, CHAIN, published=Head(2, CHAIN[1].hash)).seq == 3


def test_a_cut_off_tail_is_caught_against_the_published_head() -> None:
    with pytest.raises(ChainBrokenError, match="cut"):
        verify_chain(EVENT, CHAIN[:2], published=Head(3, CHAIN[2].hash))


def test_a_rewritten_chain_is_caught_against_the_published_head() -> None:
    rewritten = _chain({"n": 1}, {"n": 20}, {"n": 3})
    verify_chain(EVENT, rewritten)  # links up on its own
    with pytest.raises(ChainBrokenError, match="published"):
        verify_chain(EVENT, rewritten, published=Head(3, CHAIN[2].hash))


@pytest.mark.parametrize("payload", [{"name": None}, {"n": 1.5}, {"n": 2**53}])
def test_contents_that_no_longer_canonicalise_count_as_tampering(
    payload: dict[str, object],
) -> None:
    records = list(CHAIN)
    records[1] = dataclasses.replace(records[1], payload=payload)  # type: ignore[arg-type]
    with pytest.raises(ChainBrokenError) as caught:
        verify_chain(EVENT, records)
    assert caught.value.seq == 2


@pytest.mark.parametrize(
    "change",
    [
        {"payload": {"n": 99}},
        {"type": "other"},
        {"at": START},
        {"event_id": uuid.uuid4()},
        {"prev_hash": bytes(31) + b"\x01"},
        {"hash": bytes(32)},
    ],
    ids=["payload", "type", "time", "event", "prevHash", "hash"],
)
def test_tampering_with_any_field_is_detected(change: dict[str, object]) -> None:
    records = list(CHAIN)
    records[1] = dataclasses.replace(records[1], **change)  # type: ignore[arg-type]
    with pytest.raises(ChainBrokenError) as caught:
        verify_chain(EVENT, records)
    assert caught.value.seq == 2


def test_recomputing_a_tampered_records_hash_breaks_the_next_link() -> None:
    records = list(CHAIN)
    records[1] = _rehash(dataclasses.replace(records[1], payload={"n": 99}))
    with pytest.raises(ChainBrokenError) as caught:
        verify_chain(EVENT, records)
    assert (caught.value.seq, "prevHash" in caught.value.reason) == (3, True)


def test_removing_a_record_is_detected() -> None:
    with pytest.raises(ChainBrokenError) as caught:
        verify_chain(EVENT, [CHAIN[0], CHAIN[2]])
    assert caught.value.seq == 2


def test_reordering_records_is_detected() -> None:
    with pytest.raises(ChainBrokenError):
        verify_chain(EVENT, [CHAIN[1], CHAIN[0], CHAIN[2]])


def test_renumbering_after_a_removal_is_detected() -> None:
    renumbered = _rehash(dataclasses.replace(CHAIN[2], seq=2))
    with pytest.raises(ChainBrokenError) as caught:
        verify_chain(EVENT, [CHAIN[0], renumbered])
    assert "prevHash" in caught.value.reason


def test_times_must_be_timezone_aware() -> None:
    with pytest.raises(ValueError, match="timezone"):
        record_body(EVENT, 1, "note", datetime(2027, 4, 1), {})


def test_payloads_are_limited_to_canonical_values() -> None:
    body = record_body(EVENT, 1, "note", START, {"price": 9.5})  # type: ignore[dict-item]
    with pytest.raises(CanonicalJSONError):
        chain_hash(GENESIS_HASH, body)
