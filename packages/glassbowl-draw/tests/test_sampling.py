import hashlib
import hmac
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from glassbowl_draw.sampling import RandomStream, draw_order, first_positions, uniform
from glassbowl_draw.seed import derive_seed

VECTORS = Path(__file__).resolve().parents[3] / "vectors"
U64_MAX = 2**64 - 1


class ListSource:
    """Offers crafted u64 values in order and records how many were taken."""

    def __init__(self, values: list[int]) -> None:
        self.values = values
        self.consumed = 0

    def next_u64(self) -> int:
        self.consumed += 1
        return self.values[self.consumed - 1]


def load_vectors() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((VECTORS / "sequence.json").read_text(encoding="utf-8"))
    return data


# --- seed ---------------------------------------------------------------------------------


def test_seed_is_sha256_of_algorithm_beacon_and_commitment() -> None:
    beacon, commitment = bytes(range(32)), bytes(range(32, 64))
    expected = hashlib.sha256(b"glassbowl-draw/v1" + beacon + commitment).digest()
    assert derive_seed(beacon, commitment) == expected


@pytest.mark.parametrize(("beacon", "commitment"), [(b"x" * 31, b"y" * 32), (b"x" * 32, b"")])
def test_seed_inputs_must_be_32_bytes(beacon: bytes, commitment: bytes) -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        derive_seed(beacon, commitment)


# --- stream -------------------------------------------------------------------------------


def test_stream_blocks_are_hmac_of_a_big_endian_counter() -> None:
    seed = b"\x07" * 32
    stream = RandomStream(seed)
    for counter in range(3):
        msg = counter.to_bytes(8, "big")
        assert stream.next_block() == hmac.new(seed, msg, "sha256").digest()


def test_each_block_gives_four_big_endian_u64s_in_order() -> None:
    seed = b"\x07" * 32
    block0, block1 = RandomStream(seed).next_block(), RandomStream(seed)
    block1.next_block()
    expected = [int.from_bytes(block0[i : i + 8], "big") for i in range(0, 32, 8)]
    expected.append(int.from_bytes(block1.next_block()[:8], "big"))
    stream = RandomStream(seed)
    assert [stream.next_u64() for _ in range(5)] == expected


# --- uniform ------------------------------------------------------------------------------


def test_rejection_boundary_for_n_3() -> None:
    # 2**64 mod 3 == 1, so the only rejected value is 2**64 - 1.
    source = ListSource([U64_MAX, U64_MAX - 1])
    assert uniform(source, 3) == (U64_MAX - 1) % 3
    assert source.consumed == 2


def test_rejection_boundary_for_n_7() -> None:
    # 2**64 mod 7 == 2, so 2**64 - 1 and 2**64 - 2 are rejected and 2**64 - 3 is the largest kept.
    source = ListSource([U64_MAX, U64_MAX - 1, U64_MAX - 2])
    assert uniform(source, 7) == (U64_MAX - 2) % 7
    assert source.consumed == 3


def test_values_below_the_limit_are_accepted_first_time() -> None:
    source = ListSource([0, 99])
    assert uniform(source, 7) == 0
    assert source.consumed == 1


def test_n_1_still_consumes_one_value() -> None:
    source = ListSource([U64_MAX])
    assert uniform(source, 1) == 0
    assert source.consumed == 1


def test_n_must_be_positive() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        uniform(ListSource([]), 0)


# --- order --------------------------------------------------------------------------------


def test_draw_order_is_a_permutation_and_lazy() -> None:
    source = ListSource([5, 3, 0, 1, 0, 0, 0])  # each value already below its limit
    order = draw_order("ABCDEFG", source)
    assert next(order) == "F"  # j = 0 + 5
    assert source.consumed == 1
    assert sorted([*["F"], *order]) == list("ABCDEFG")


def test_first_positions_is_a_prefix_of_the_full_order() -> None:
    seed = b"\x01" * 32
    full = first_positions(seed, 50, 50)
    assert sorted(full) == list(range(50))
    assert first_positions(seed, 50, 5) == full[:5]


def test_first_positions_rejects_bad_counts() -> None:
    with pytest.raises(ValueError, match="count"):
        first_positions(b"\x01" * 32, 3, 4)


# --- vectors ------------------------------------------------------------------------------


@pytest.mark.parametrize("case", load_vectors()["uniform"], ids=lambda c: f"n={c['n']}")
def test_uniform_vectors(case: dict[str, Any]) -> None:
    source = ListSource([int(v) for v in case["u64s"]])
    assert uniform(source, int(case["n"])) == int(case["result"])
    assert source.consumed == len(case["u64s"])


@pytest.mark.parametrize("case", load_vectors()["draws"], ids=lambda c: c["seed"][:8])
def test_draw_vectors(case: dict[str, Any]) -> None:
    beacon, commitment = case["beaconRandomness"], case["commitmentHash"]
    seed = derive_seed(bytes.fromhex(beacon), bytes.fromhex(commitment))
    assert seed.hex() == case["seed"]

    stream = RandomStream(seed)
    assert [stream.next_block().hex() for _ in case["blocks"]] == case["blocks"]
    stream = RandomStream(seed)
    assert [str(stream.next_u64()) for _ in case["u64s"]] == case["u64s"]

    for order in case["orders"]:
        positions = first_positions(seed, order["poolSize"], len(order["positions"]))
        assert positions == order["positions"]


# --- bias ---------------------------------------------------------------------------------

# Chi-square critical value for 6 degrees of freedom at p = 0.001. The stream is seeded, so the
# test is deterministic: it can't flake, it only fails if the distribution is actually skewed.
CHI_SQUARE_6_DF_P001 = 22.458


@pytest.mark.slow
def test_uniform_shows_no_bias_over_100_000_draws() -> None:
    stream = RandomStream(derive_seed(b"\x00" * 32, b"\x01" * 32))
    draws, n = 100_000, 7
    counts = Counter(uniform(stream, n) for _ in range(draws))
    expected = draws / n
    chi_square = sum((counts[k] - expected) ** 2 / expected for k in range(n))
    assert chi_square < CHI_SQUARE_6_DF_P001
