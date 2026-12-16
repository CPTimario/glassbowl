/** Seed derivation for a batch draw, kept apart from sampling on purpose: a different seed source
 * could replace it without touching how winners are drawn from a seed. */

import { sha256 } from '@noble/hashes/sha2.js'
import { concatBytes, utf8ToBytes } from '@noble/hashes/utils.js'

import { ALGORITHM } from './algorithm.ts'

export const HASH_SIZE = 32

/** ``SHA-256("glassbowl-draw/v1" ‖ beaconRandomness ‖ commitmentHash)``, both inputs 32 bytes. */
export function deriveSeed(beaconRandomness: Uint8Array, commitmentHash: Uint8Array): Uint8Array {
  for (const [name, value] of [['beaconRandomness', beaconRandomness], ['commitmentHash', commitmentHash]] as const) {
    if (value.length !== HASH_SIZE) throw new Error(`${name} must be ${HASH_SIZE} bytes, got ${value.length}`)
  }
  return sha256(concatBytes(utf8ToBytes(ALGORITHM), beaconRandomness, commitmentHash))
}
