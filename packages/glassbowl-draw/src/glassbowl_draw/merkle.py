"""Merkle root of an entry pool, in the style of RFC 9162 (Certificate Transparency v2) §2.1.1.

A commitment carries only the root, yet the root binds the exact ordered list of entries. Each
entry becomes a leaf whose bytes hold its public ID and a hash of its private columns, so private
data never appears in a commitment but still can't be changed without changing the root.
"""

import hashlib
from collections.abc import Mapping, Sequence

from glassbowl_draw.canonical import CanonicalJSONError, canonical_json

LEAF_PREFIX = b"\x00"
NODE_PREFIX = b"\x01"


class EmptyPoolError(ValueError):
    """Raised for a pool with no entries: there is nothing to draw from or commit to."""


def entry_leaf(public_id: str, private_columns: Mapping[str, str]) -> bytes:
    """Leaf bytes for one entry: ``{"id": publicId, "private": sha256hex(canonical(private))}``.

    The public ID and every private column name and value must be strings.
    """
    if not isinstance(public_id, str) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in private_columns.items()
    ):
        raise CanonicalJSONError("entry IDs and private columns must be strings")
    private_hash = hashlib.sha256(canonical_json(private_columns)).hexdigest()
    return canonical_json({"id": public_id, "private": private_hash})


def leaf_hash(leaf: bytes) -> bytes:
    """``SHA-256(0x00 ‖ leaf)``."""
    return hashlib.sha256(LEAF_PREFIX + leaf).digest()


def node_hash(left: bytes, right: bytes) -> bytes:
    """``SHA-256(0x01 ‖ left ‖ right)``."""
    return hashlib.sha256(NODE_PREFIX + left + right).digest()


def merkle_root(leaves: Sequence[bytes]) -> bytes:
    """Root hash over ``leaves`` in order. Raises :class:`EmptyPoolError` when there are none."""
    if not leaves:
        raise EmptyPoolError("the pool has no entries")
    return _subtree_hash(leaves, 0, len(leaves))


def _subtree_hash(leaves: Sequence[bytes], start: int, end: int) -> bytes:
    size = end - start
    if size == 1:
        return leaf_hash(leaves[start])
    split = start + _largest_power_of_two_below(size)
    return node_hash(_subtree_hash(leaves, start, split), _subtree_hash(leaves, split, end))


def _largest_power_of_two_below(n: int) -> int:
    """Largest power of two strictly less than ``n`` (for ``n >= 2``): where RFC 9162 splits."""
    return 1 << ((n - 1).bit_length() - 1)
