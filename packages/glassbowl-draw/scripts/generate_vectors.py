"""Regenerate the shared test vectors in ``vectors/`` from the Python implementation.

Run with ``just vectors``. Vectors are part of the ``glassbowl-draw/v1`` contract: once published,
a changed file means changed behaviour, which needs a new algorithm version (see CLAUDE.md).
"""

import hashlib
import json
from pathlib import Path
from typing import Any

from glassbowl_draw import ALGORITHM
from glassbowl_draw.merkle import entry_leaf, merkle_root
from glassbowl_draw.sampling import RandomStream, first_positions, uniform
from glassbowl_draw.seed import derive_seed

VECTORS = Path(__file__).resolve().parents[3] / "vectors"

# RFC 6962 reference leaves, as used by transparency-dev/merkle (testonly/constants.go).
REFERENCE_LEAVES = [
    "",
    "00",
    "10",
    "2021",
    "3031",
    "40414243",
    "5051525354555657",
    "606162636465666768696a6b6c6d6e6f",
]

SMALL_POOL = [
    {"id": "E-0001", "private": {"name": "Ana Santos", "email": "ana@example.com"}},
    {"id": "E-0002", "private": {"name": "José Ñúñez", "email": "jose@example.com"}},
    {"id": "E-0003", "private": {"name": "Zoë Ødegård", "table": "7"}},
    {"id": "E-0004", "private": {}},
    {"id": "Ticket 0005", "private": {"name": "李雷", "phone": "+44 20 7946 0005"}},
    {"id": "E-0006", "private": {"name": "Volunteer desk"}},
    {"id": "E-0007", "private": {"name": "Door prize box 🎁"}},
]


def pool_case(name: str, entries: list[dict[str, Any]], *, with_leaves: bool) -> dict[str, Any]:
    leaves = [entry_leaf(e["id"], e["private"]) for e in entries]
    case: dict[str, Any] = {"name": name, "entries": entries}
    if with_leaves:
        case["leaves"] = [leaf.hex() for leaf in leaves]
    case["root"] = merkle_root(leaves).hex()
    return case


def merkle_vectors() -> dict[str, Any]:
    reference = [bytes.fromhex(leaf) for leaf in REFERENCE_LEAVES]
    large = [{"id": f"E-{i:04d}", "private": {"name": f"Entry {i}"}} for i in range(1, 1001)]
    return {
        "algorithm": ALGORITHM,
        "description": (
            "Merkle root of an entry pool (RFC 9162 style). treeHashing checks the tree alone "
            "against RFC 6962 reference values; pools check leaf encoding and the tree together. "
            "Hex strings are lowercase; leaves are the leaf bytes before hashing."
        ),
        "treeHashing": [
            {"leaves": REFERENCE_LEAVES[:n], "root": merkle_root(reference[:n]).hex()}
            for n in range(1, len(reference) + 1)
        ],
        "pools": [
            *(pool_case(f"{n} entries", SMALL_POOL[:n], with_leaves=True) for n in (1, 2, 3, 7)),
            pool_case("1000 entries", large, with_leaves=False),
        ],
    }


class _ListSource:
    def __init__(self, values: list[int]) -> None:
        self.values, self.consumed = values, 0

    def next_u64(self) -> int:
        self.consumed += 1
        return self.values[self.consumed - 1]


def _test_hash(label: str) -> bytes:
    return hashlib.sha256(label.encode()).digest()


def sequence_vectors() -> dict[str, Any]:
    u64_max = 2**64 - 1
    crafted = [
        # n, u64 values offered in order; the last one is accepted.
        (3, [u64_max, u64_max - 1]),
        (7, [u64_max, u64_max - 1, u64_max - 2]),
        (7, [u64_max - 3]),
        (1, [u64_max]),
        # Worst case: almost half of all u64 values are rejected (limit is 2**63 + 1).
        (2**63 + 1, [2**63 + 1, u64_max, 2**63]),
    ]
    uniform_cases = []
    for n, values in crafted:
        source = _ListSource(values)
        result = uniform(source, n)
        assert source.consumed == len(values)
        uniform_cases.append({"n": str(n), "u64s": [str(v) for v in values], "result": str(result)})

    draws = []
    for index in (1, 2, 3):
        beacon, commitment = _test_hash(f"beacon {index}"), _test_hash(f"commitment {index}")
        seed = derive_seed(beacon, commitment)
        stream = RandomStream(seed)
        blocks = [stream.next_block() for _ in range(3)]
        u64s_stream = RandomStream(seed)
        draws.append(
            {
                "beaconRandomness": beacon.hex(),
                "commitmentHash": commitment.hex(),
                "seed": seed.hex(),
                "blocks": [block.hex() for block in blocks],
                "u64s": [str(u64s_stream.next_u64()) for _ in range(8)],
                "orders": [
                    {"poolSize": size, "positions": first_positions(seed, size, min(size, 12))}
                    for size in (1, 2, 3, 7, 12, 100, 1000)
                ],
            }
        )
    return {
        "algorithm": ALGORITHM,
        "description": (
            "Seed derivation, the HMAC-SHA256 stream, uniform(n) by rejection, and the first "
            "positions of a partial Fisher-Yates shuffle. u64 values and n are decimal strings "
            "(they exceed 2^53). Positions are 0-based leaf indices; each order lists the first "
            "min(poolSize, 12) positions."
        ),
        "uniform": uniform_cases,
        "draws": draws,
    }


def write(name: str, data: dict[str, Any]) -> None:
    path = VECTORS / name
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {path.relative_to(VECTORS.parent)}")


if __name__ == "__main__":
    write("merkle.json", merkle_vectors())
    write("sequence.json", sequence_vectors())
