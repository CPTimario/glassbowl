import json
from pathlib import Path
from typing import Any

import pytest

from glassbowl_draw.canonical import CanonicalJSONError
from glassbowl_draw.merkle import (
    EmptyPoolError,
    entry_leaf,
    entry_leaf_from_hash,
    leaf_hash,
    merkle_root,
    merkle_root_from_hashes,
    node_hash,
    private_columns_hash,
)

VECTORS = Path(__file__).resolve().parents[3] / "vectors"

# Root hashes for trees of 1-8 leaves built from the RFC 6962 reference leaves, copied from
# transparency-dev/merkle testonly/constants.go (also in Chromium's ct_log_verifier_unittest.cc).
# Independent of this implementation and of vectors/merkle.json.
RFC6962_LEAVES = [
    b"",
    b"\x00",
    b"\x10",
    b"\x20\x21",
    b"\x30\x31",
    b"\x40\x41\x42\x43",
    bytes(range(0x50, 0x58)),
    bytes(range(0x60, 0x70)),
]
RFC6962_ROOTS = [
    "6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d",
    "fac54203e7cc696cf0dfcb42c92a1d9dbaf70ad9e621f4bd8d98662f00e3c125",
    "aeb6bcfe274b70a14fb067a5e5578264db0fa9b51af5e0ba159158f329e06e77",
    "d37ee418976dd95753c1c73862b9398fa2a2cf9b4ff0fdfe8b30cd95209614b7",
    "4e3bbb1f7b478dcfe71fb631631519a3bca12c9aefca1612bfce4c13a86264d4",
    "76e67dadbcdf1e10e1b74ddc608abd2f98dfb16fbce75277b5232a127f2087ef",
    "ddb89be403809e325750d3d263cd78929c2942b7942a34b77e122c9594a74c8c",
    "5dc9da79a70659a9ad559cb701ded9a2ab9d823aad2f4960cfe370eff4604328",
]


def load_vectors() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((VECTORS / "merkle.json").read_text(encoding="utf-8"))
    return data


def pool_leaves(entries: list[dict[str, Any]]) -> list[bytes]:
    return [entry_leaf(e["id"], e["private"]) for e in entries]


@pytest.mark.parametrize("size", range(1, 9))
def test_tree_matches_rfc6962_reference_roots(size: int) -> None:
    assert merkle_root(RFC6962_LEAVES[:size]).hex() == RFC6962_ROOTS[size - 1]


def test_tree_hashing_vectors() -> None:
    for case in load_vectors()["treeHashing"]:
        leaves = [bytes.fromhex(leaf) for leaf in case["leaves"]]
        assert merkle_root(leaves).hex() == case["root"]


@pytest.mark.parametrize("case", load_vectors()["pools"], ids=lambda case: case["name"])
def test_pool_vectors(case: dict[str, Any]) -> None:
    leaves = pool_leaves(case["entries"])
    if "leaves" in case:
        assert [leaf.hex() for leaf in leaves] == case["leaves"]
    assert merkle_root(leaves).hex() == case["root"]


def test_pool_vectors_cover_required_sizes() -> None:
    sizes = sorted(len(case["entries"]) for case in load_vectors()["pools"])
    assert sizes == [1, 2, 3, 7, 1000]


def test_leaf_bytes_bind_id_and_private_columns_but_hide_them() -> None:
    leaf = entry_leaf("E-0001", {"name": "Ana Santos"})
    assert leaf.startswith(b'{"id":"E-0001","private":"')
    assert b"Ana" not in leaf
    assert leaf != entry_leaf("E-0001", {"name": "Ana Santoz"})
    assert leaf != entry_leaf("E-0002", {"name": "Ana Santos"})


def test_private_column_order_does_not_matter() -> None:
    assert entry_leaf("E-1", {"a": "1", "b": "2"}) == entry_leaf("E-1", {"b": "2", "a": "1"})


def test_changing_one_entry_changes_the_root() -> None:
    entries = load_vectors()["pools"][-1]["entries"]
    original = merkle_root(pool_leaves(entries))
    for index in (0, 499, 999):
        changed = [dict(e) for e in entries]
        changed[index] = {"id": changed[index]["id"], "private": {"name": "someone else"}}
        assert merkle_root(pool_leaves(changed)) != original


def test_changing_the_order_changes_the_root() -> None:
    leaves = pool_leaves(load_vectors()["pools"][3]["entries"])
    swapped = [leaves[1], leaves[0], *leaves[2:]]
    assert merkle_root(swapped) != merkle_root(leaves)


def test_leaf_and_node_hashes_are_domain_separated() -> None:
    left, right = leaf_hash(b"a"), leaf_hash(b"b")
    # A node can't be passed off as a leaf with the same bytes, or the other way round.
    assert node_hash(left, right) != leaf_hash(left + right)


def test_empty_pool_is_an_error() -> None:
    with pytest.raises(EmptyPoolError):
        merkle_root([])


@pytest.mark.parametrize(
    ("public_id", "private"),
    [(1, {}), ("E-1", {"age": 30}), ("E-1", {1: "x"})],
    ids=["int id", "int value", "int key"],
)
def test_entry_leaf_requires_strings(public_id: Any, private: Any) -> None:
    with pytest.raises(CanonicalJSONError, match="strings"):
        entry_leaf(public_id, private)


def test_a_leaf_can_be_rebuilt_from_the_stored_private_hash() -> None:
    columns = {"name": "Ada Lovelace", "email": "ada@example.com"}
    rebuilt = entry_leaf_from_hash("E-0001", private_columns_hash(columns))
    assert rebuilt == entry_leaf("E-0001", columns)


def test_a_stored_private_hash_must_be_lowercase_hex() -> None:
    with pytest.raises(ValueError, match="hex"):
        entry_leaf_from_hash("E-0001", "AB" * 32)


def _recursive_root(leaves: list[bytes]) -> bytes:
    """RFC 9162 §2.1.1 as written: split at the largest power of two below the size."""
    if len(leaves) == 1:
        return leaf_hash(leaves[0])
    split = 1 << ((len(leaves) - 1).bit_length() - 1)
    return node_hash(_recursive_root(leaves[:split]), _recursive_root(leaves[split:]))


def test_root_matches_the_recursive_definition_at_every_size() -> None:
    leaves = [i.to_bytes(2, "big") for i in range(300)]
    for size in range(1, len(leaves) + 1):
        assert merkle_root(leaves[:size]) == _recursive_root(leaves[:size]), size


def test_root_from_leaf_hashes_is_the_same_root() -> None:
    leaves = [bytes([i]) for i in range(13)]
    assert merkle_root_from_hashes([leaf_hash(leaf) for leaf in leaves]) == merkle_root(leaves)
    with pytest.raises(EmptyPoolError):
        merkle_root_from_hashes([])
