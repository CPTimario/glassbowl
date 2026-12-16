/** Merkle root of an entry pool, in the style of RFC 9162 (Certificate Transparency v2) §2.1.1.
 *
 * A commitment carries only the root, yet the root binds the exact ordered list of entries. Each
 * entry becomes a leaf whose bytes hold its public ID and a hash of its private columns, so private
 * data never appears in a commitment but still can't be changed without changing the root. */

import { sha256 } from '@noble/hashes/sha2.js'
import { bytesToHex, concatBytes } from '@noble/hashes/utils.js'

import { CanonicalJSONError, canonicalJson } from './canonical.ts'

const LEAF_PREFIX = Uint8Array.of(0)
const NODE_PREFIX = Uint8Array.of(1)
const PRIVATE_HASH = /^[0-9a-f]{64}$/

/** A pool with no entries: there is nothing to draw from or commit to. */
export class EmptyPoolError extends Error {}

/** Leaf bytes for one entry: ``{"id": publicId, "private": sha256hex(canonical(private))}``. The
 * public ID and every private column name and value must be strings. */
export function entryLeaf(publicId: string, privateColumns: Readonly<Record<string, string>>): Uint8Array {
  if (typeof publicId !== 'string') throw new CanonicalJSONError('entry IDs and private columns must be strings')
  return entryLeafFromHash(publicId, privateColumnsHash(privateColumns))
}

/** ``sha256hex(canonical(private))``: what a leaf keeps of an entry's private columns. */
export function privateColumnsHash(privateColumns: Readonly<Record<string, string>>): string {
  if (!Object.values(privateColumns).every((value) => typeof value === 'string')) {
    throw new CanonicalJSONError('entry IDs and private columns must be strings')
  }
  return bytesToHex(sha256(canonicalJson(privateColumns)))
}

/** The same leaf as {@link entryLeaf}, from a stored {@link privateColumnsHash}: what the public
 * entry list gives, since it never holds the private columns themselves. */
export function entryLeafFromHash(publicId: string, privateHash: string): Uint8Array {
  if (typeof publicId !== 'string') throw new CanonicalJSONError('entry IDs and private columns must be strings')
  if (typeof privateHash !== 'string' || !PRIVATE_HASH.test(privateHash)) {
    throw new Error('the private hash must be 64 lowercase hex characters')
  }
  return canonicalJson({ id: publicId, private: privateHash })
}

/** ``SHA-256(0x00 ‖ leaf)``. */
export const leafHash = (leaf: Uint8Array): Uint8Array => sha256(concatBytes(LEAF_PREFIX, leaf))

/** ``SHA-256(0x01 ‖ left ‖ right)``. */
export const nodeHash = (left: Uint8Array, right: Uint8Array): Uint8Array => sha256(concatBytes(NODE_PREFIX, left, right))

/** Root hash over ``leaves`` in order. Throws {@link EmptyPoolError} when there are none. */
export const merkleRoot = (leaves: readonly Uint8Array[]): Uint8Array => merkleRootFromHashes(leaves.map(leafHash))

/** The same root as {@link merkleRoot}, from the leaves' {@link leafHash} values: a raffle hashes
 * each entry's leaf once and reuses it for every pool the entry is in. */
export function merkleRootFromHashes(hashes: readonly Uint8Array[]): Uint8Array {
  if (hashes.length === 0) throw new EmptyPoolError('the pool has no entries')
  // RFC 9162 splits at the largest power of two below the size, so every left subtree is perfect.
  // Hashing pairs level by level and carrying an odd last node up unchanged builds exactly those
  // subtrees, without recursion.
  let level = [...hashes]
  while (level.length > 1) {
    const paired: Uint8Array[] = []
    for (let i = 0; i + 1 < level.length; i += 2) paired.push(nodeHash(level[i]!, level[i + 1]!))
    if (level.length % 2) paired.push(level.at(-1)!)
    level = paired
  }
  return level[0]!
}
