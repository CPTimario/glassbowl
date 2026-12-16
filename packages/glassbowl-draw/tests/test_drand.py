import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from glassbowl_draw.drand import (
    CHAIN_HASH,
    DST,
    GENESIS_TIME,
    PUBLIC_KEY,
    Beacon,
    BeaconSignatureInvalidError,
    BeaconUnavailableError,
    DrandClient,
    parse_beacon,
    round_at,
    round_time,
    signature_is_valid,
    verify_beacon,
)

# Recorded from the public relays; tests never touch the network.
FIXTURES = Path(__file__).parent / "fixtures"
ROUND_1000: dict[str, Any] = json.loads((FIXTURES / "drand_round_1000.json").read_text())
LATER: dict[str, Any] = json.loads((FIXTURES / "drand_round_34839863.json").read_text())


def body(beacon: dict[str, Any]) -> bytes:
    return json.dumps(beacon).encode()


def tampered(beacon: dict[str, Any]) -> dict[str, Any]:
    signature = bytearray.fromhex(beacon["signature"])
    signature[-1] ^= 1
    return {**beacon, "signature": signature.hex()}


# --- verification -------------------------------------------------------------------------


def test_round_1000_fixture_is_the_expected_beacon() -> None:
    assert ROUND_1000["randomness"].startswith("fe290bec")
    assert ROUND_1000["randomness"].endswith("4fdd")


@pytest.mark.parametrize("recorded", [ROUND_1000, LATER], ids=["round 1000", "later round"])
def test_genuine_beacons_verify(recorded: dict[str, Any]) -> None:
    beacon = parse_beacon(body(recorded), recorded["round"])
    assert beacon == Beacon(
        recorded["round"],
        bytes.fromhex(recorded["randomness"]),
        bytes.fromhex(recorded["signature"]),
    )


def test_signature_for_another_round_fails() -> None:
    assert not signature_is_valid(1001, bytes.fromhex(ROUND_1000["signature"]))


def test_tampered_signature_is_rejected() -> None:
    bad = tampered(ROUND_1000)
    with pytest.raises(BeaconSignatureInvalidError):
        verify_beacon(1000, bytes.fromhex(bad["signature"]), hashlib.sha256(b"x").digest())
    # Even with randomness that matches the tampered signature, the signature itself fails.
    signature = bytes.fromhex(bad["signature"])
    with pytest.raises(BeaconSignatureInvalidError, match="does not verify"):
        verify_beacon(1000, signature, hashlib.sha256(signature).digest())


def test_randomness_must_be_the_hash_of_the_signature() -> None:
    signature = bytes.fromhex(ROUND_1000["signature"])
    with pytest.raises(BeaconSignatureInvalidError, match="randomness"):
        verify_beacon(1000, signature, bytes(32))


# x = 4 is on the curve but outside the G1 subgroup: a signature there must fail (spec §6).
OFF_SUBGROUP = b"\x80" + b"\x00" * 46 + b"\x04"


@pytest.mark.parametrize(
    "signature", [b"", b"\x00" * 48, b"\xc0" + b"\x00" * 47, b"\x01" * 96, OFF_SUBGROUP]
)
def test_malformed_signatures_are_invalid(signature: bytes) -> None:
    assert not signature_is_valid(1000, signature)


@pytest.mark.parametrize("round_", ["1000", 1000.5, True, 0, -1, 2**64 + 1000])
def test_a_relay_round_must_be_a_u64_json_integer(round_: object) -> None:
    with pytest.raises(ValueError, match="malformed"):
        parse_beacon(json.dumps({**ROUND_1000, "round": round_}).encode(), None)


def test_rounds_outside_a_u64_never_verify() -> None:
    signature = bytes.fromhex(ROUND_1000["signature"])
    assert not signature_is_valid(2**64 + 1000, signature)
    assert not signature_is_valid(0, signature)


@pytest.mark.slow
def test_pure_python_bls_agrees_with_arkworks() -> None:
    """Slow cross-check: py_ecc, a separate pure-Python BLS implementation, agrees."""
    from py_ecc.bls.hash_to_curve import hash_to_G1  # noqa: PLC0415
    from py_ecc.bls.point_compression import decompress_G1, decompress_G2  # noqa: PLC0415
    from py_ecc.bls.typing import G1Compressed  # noqa: PLC0415
    from py_ecc.optimized_bls12_381.optimized_curve import G2  # noqa: PLC0415
    from py_ecc.optimized_bls12_381.optimized_pairing import pairing  # noqa: PLC0415

    def py_ecc_valid(round_: int, signature: bytes) -> bool:
        sig = decompress_G1(G1Compressed(int.from_bytes(signature, "big")))
        key = decompress_G2(
            (int.from_bytes(PUBLIC_KEY[:48], "big"), int.from_bytes(PUBLIC_KEY[48:], "big"))  # type: ignore[arg-type]
        )
        message = hashlib.sha256(round_.to_bytes(8, "big")).digest()
        # py_ecc annotates the hash function as a hash object; it expects the constructor.
        hashed = hash_to_G1(message, DST, hashlib.sha256)  # type: ignore[arg-type]
        return bool(pairing(G2, sig) == pairing(key, hashed))

    signature = bytes.fromhex(ROUND_1000["signature"])
    assert py_ecc_valid(1000, signature) is signature_is_valid(1000, signature) is True
    assert py_ecc_valid(1001, signature) is signature_is_valid(1001, signature) is False


# --- round timing -------------------------------------------------------------------------


def test_round_numbering_follows_genesis_and_period() -> None:
    assert round_at(GENESIS_TIME) == 1
    assert round_at(GENESIS_TIME + 2.9) == 1
    assert round_at(GENESIS_TIME + 3) == 2
    assert round_time(1000) == GENESIS_TIME + 999 * 3
    assert round_at(round_time(1000)) == 1000


def test_round_at_rejects_times_before_genesis() -> None:
    with pytest.raises(ValueError, match="not started"):
        round_at(GENESIS_TIME - 1)


# --- client: failover, retries, timeouts --------------------------------------------------


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class FakeTransport:
    """Serves scripted responses per relay host. An exception is raised; bytes are returned.
    Each request takes ``latency`` seconds of fake time."""

    def __init__(self, clock: FakeClock, script: dict[str, list[bytes | Exception]]) -> None:
        self.clock, self.script = clock, script
        self.calls: list[tuple[str, float]] = []
        self.latency = 0.5

    def __call__(self, url: str, timeout: float) -> bytes:
        host = url.split("/")[2]
        self.calls.append((host, timeout))
        self.clock.now += min(self.latency, timeout)
        responses = self.script.get(host, [])
        response = responses.pop(0) if len(responses) > 1 else (responses or [OSError("down")])[0]
        if isinstance(response, Exception):
            raise response
        return response


def client(transport: FakeTransport, clock: FakeClock, **kwargs: Any) -> DrandClient:
    return DrandClient(("a", "b", "c"), transport, clock=clock, sleep=clock.sleep, **kwargs)


def test_fetch_uses_the_chain_hash_and_round_in_the_url() -> None:
    clock = FakeClock()
    urls: list[str] = []

    def transport(url: str, timeout: float) -> bytes:
        urls.append(url)
        return body(ROUND_1000)

    DrandClient(("relay.example",), transport, clock=clock, sleep=clock.sleep).fetch(1000)
    assert urls == [f"https://relay.example/{CHAIN_HASH}/public/1000"]


def test_fails_over_to_the_next_relay() -> None:
    clock = FakeClock()
    transport = FakeTransport(clock, {"a": [OSError("refused")], "b": [body(ROUND_1000)]})
    assert client(transport, clock).fetch(1000).round == 1000
    assert [host for host, _ in transport.calls] == ["a", "b"]


def test_timeouts_count_as_failures_and_respect_the_deadline() -> None:
    clock = FakeClock()
    transport = FakeTransport(clock, {"a": [TimeoutError("slow")], "b": [body(ROUND_1000)]})
    transport.latency = 5.0
    assert client(transport, clock, request_timeout=2.0).fetch(1000).round == 1000
    assert all(timeout <= 2.0 for _, timeout in transport.calls)


def test_retries_until_the_round_is_published() -> None:
    clock = FakeClock()
    too_early = OSError("HTTP Error 425: Too Early")
    transport = FakeTransport(
        clock,
        {"a": [too_early, too_early, body(ROUND_1000)], "b": [too_early], "c": [too_early]},
    )
    assert client(transport, clock).fetch(1000).round == 1000
    assert [host for host, _ in transport.calls] == ["a", "b", "c", "a", "b", "c", "a"]


def test_gives_up_after_the_deadline() -> None:
    clock = FakeClock()
    transport = FakeTransport(clock, {})
    with pytest.raises(BeaconUnavailableError, match="unavailable after 120s"):
        client(transport, clock).fetch(1000)
    assert 120.0 <= clock.now < 121.0
    assert {host for host, _ in transport.calls} == {"a", "b", "c"}


def test_malformed_or_wrong_round_responses_move_on_to_the_next_relay() -> None:
    clock = FakeClock()
    transport = FakeTransport(
        clock,
        {"a": [b"<html>gateway error</html>"], "b": [body(LATER)], "c": [body(ROUND_1000)]},
    )
    assert client(transport, clock).fetch(1000).round == 1000


def test_a_tampered_beacon_raises_at_once_without_trying_other_relays() -> None:
    clock = FakeClock()
    transport = FakeTransport(clock, {"a": [body(tampered(ROUND_1000))], "b": [body(ROUND_1000)]})
    with pytest.raises(BeaconSignatureInvalidError):
        client(transport, clock).fetch(1000)
    assert [host for host, _ in transport.calls] == ["a"]


def test_fetch_rejects_round_zero() -> None:
    clock = FakeClock()
    with pytest.raises(ValueError, match="start at 1"):
        client(FakeTransport(clock, {}), clock).fetch(0)


def test_latest_asks_for_the_latest_round_and_verifies_it() -> None:
    clock = FakeClock()
    urls: list[str] = []

    def transport(url: str, timeout: float) -> bytes:
        urls.append(url)
        return body(ROUND_1000)

    latest = DrandClient(("relay.example",), transport, clock=clock, sleep=clock.sleep).latest()
    assert latest.round == 1000
    assert urls == [f"https://relay.example/{CHAIN_HASH}/public/latest"]


def test_a_tampered_latest_round_is_rejected() -> None:
    clock = FakeClock()
    transport = FakeTransport(clock, {"a": [body(tampered(ROUND_1000))]})
    with pytest.raises(BeaconSignatureInvalidError):
        client(transport, clock).latest()


def test_latest_gives_up_after_the_deadline() -> None:
    clock = FakeClock()
    with pytest.raises(BeaconUnavailableError, match="the latest round unavailable"):
        client(FakeTransport(clock, {}), clock, give_up_after=5.0).latest()
