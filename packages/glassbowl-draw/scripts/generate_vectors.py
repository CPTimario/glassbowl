"""Regenerate the shared test vectors in ``vectors/`` from the Python implementation.

Run with ``just vectors``. Vectors are part of the ``glassbowl-draw/v1`` contract: once published,
a changed file means changed behaviour, which needs a new algorithm version (see CLAUDE.md).
"""

import json
from pathlib import Path
from typing import Any

from glassbowl_draw import ALGORITHM
from glassbowl_draw.merkle import entry_leaf, merkle_root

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


def write(name: str, data: dict[str, Any]) -> None:
    path = VECTORS / name
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {path.relative_to(VECTORS.parent)}")


if __name__ == "__main__":
    write("merkle.json", merkle_vectors())
