/** drand quicknet: checking a beacon against the pinned key (spec §6).
 *
 * quicknet uses the ``bls-unchained-g1-rfc9380`` scheme: signatures on G1, the public key on G2,
 * each round signed on its own. A beacon is genuine when its signature verifies on
 * ``SHA-256(u64be(round))`` against the key below, and its randomness is ``SHA-256(signature)``.
 * The key is pinned here and never taken from a relay, so a relay can withhold a beacon but can't
 * forge one. Fetching is left to the caller. */

import { bls12_381 } from '@noble/curves/bls12-381.js'
import { sha256 } from '@noble/hashes/sha2.js'
import { bytesToHex, hexToBytes } from '@noble/hashes/utils.js'

import { u64be } from './sampling.ts'

export const CHAIN_HASH = '52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971'
export const PUBLIC_KEY = hexToBytes(
  '83cf0f2896adee7eb8b5f01fcad3912212c437e0073e911fb90022d3e760183c' +
    '8c4b450b6a0a6c3ac6a5776a2d1064510d1fec758c921cc22b0e17e63aaf4bcb' +
    '5ed66304de9cf809bd274ca73bab4af5a6e9c76a4bc09e76eae8991ef5ece45a',
)
export const GENESIS_TIME = 1692803367
export const PERIOD_SECONDS = 3
export const DST = 'BLS_SIG_BLS12381G1_XMD:SHA-256_SSWU_RO_NUL_'
export const RELAYS = ['api.drand.sh', 'api2.drand.sh', 'api3.drand.sh', 'drand.cloudflare.com'] as const

/** A relay served a beacon that doesn't verify against the pinned key: treat it as tampering. */
export class BeaconSignatureInvalidError extends Error {}

export type Beacon = { round: number; randomness: Uint8Array; signature: Uint8Array }

/** The latest round published at ``unixTime`` (seconds): ``floor((t - genesis) / period) + 1``. */
export function roundAt(unixTime: number): number {
  if (unixTime < GENESIS_TIME) throw new Error('quicknet had not started at that time')
  return Math.floor((unixTime - GENESIS_TIME) / PERIOD_SECONDS) + 1
}

/** Unix time (seconds) at which ``round`` is published. */
export const roundTime = (round: number): number => GENESIS_TIME + (round - 1) * PERIOD_SECONDS

/** Where a relay serves ``round``. */
export const beaconUrl = (relay: string, round: number): string => `https://${relay}/${CHAIN_HASH}/public/${round}`

/** Whether ``signature`` is quicknet's signature of ``round``. Malformed signatures, and points
 * off the curve or outside the G1 subgroup, are not. */
export function signatureIsValid(round: number, signature: Uint8Array): boolean {
  const bls = bls12_381.shortSignatures
  if (!Number.isSafeInteger(round) || round < 1) return false
  try {
    const message = bls.hash(sha256(u64be(round)), DST)
    return bls.verify(signature, message, PUBLIC_KEY)
  } catch {
    return false // noble throws for encodings of the wrong length
  }
}

/** The beacon if it's genuine, else throws {@link BeaconSignatureInvalidError}. */
export function verifyBeacon(round: number, signature: Uint8Array, randomness: Uint8Array): Beacon {
  if (bytesToHex(sha256(signature)) !== bytesToHex(randomness)) {
    throw new BeaconSignatureInvalidError(`round ${round}: randomness is not SHA-256(signature)`)
  }
  if (!signatureIsValid(round, signature)) throw new BeaconSignatureInvalidError(`round ${round}: signature does not verify`)
  return { round, randomness, signature }
}

/** Parse a relay's JSON answer and verify it. ``expectedRound`` is ``null`` for the latest round,
 * whichever it is. Throws a plain ``Error`` when the answer is malformed or for another round (a
 * relay problem: try the next relay) and {@link BeaconSignatureInvalidError} when it's well formed
 * but not genuine. */
export function parseBeacon(body: string, expectedRound: number | null): Beacon {
  let round: number
  let signature: Uint8Array
  let randomness: Uint8Array
  try {
    const data = JSON.parse(body) as { round: unknown; signature: unknown; randomness: unknown }
    // A safe integer ≥ 1: past 2^53 a number is already rounded to another round.
    if (typeof data.round !== 'number' || !Number.isSafeInteger(data.round) || data.round < 1) {
      throw new Error(`round ${JSON.stringify(data.round)}`)
    }
    if (typeof data.signature !== 'string' || typeof data.randomness !== 'string') throw new Error('no signature')
    round = data.round
    signature = hexToBytes(data.signature)
    randomness = hexToBytes(data.randomness)
  } catch (error) {
    throw new Error(`malformed beacon response: ${error instanceof Error ? error.message : String(error)}`)
  }
  if (expectedRound !== null && round !== expectedRound) throw new Error(`asked for round ${expectedRound}, got round ${round}`)
  return verifyBeacon(round, signature, randomness)
}

