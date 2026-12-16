import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { sha256 } from '@noble/hashes/sha2.js'
import { bytesToHex, hexToBytes, utf8ToBytes } from '@noble/hashes/utils.js'
import { describe, expect, test } from 'vitest'

import {
  BeaconSignatureInvalidError,
  beaconUrl,
  GENESIS_TIME,
  parseBeacon,
  roundAt,
  roundTime,
  signatureIsValid,
  verifyBeacon,
} from '../src/index.ts'

type Recorded = { round: number; randomness: string; signature: string }

// Recorded from the public relays, shared with the Python suite; tests never touch the network.
const FIXTURES = join(import.meta.dirname, '../../glassbowl-draw/tests/fixtures')
const recorded = (name: string): Recorded => JSON.parse(readFileSync(join(FIXTURES, name), 'utf8'))
const ROUND_1000 = recorded('drand_round_1000.json')
const LATER = recorded('drand_round_34839863.json')

function tampered(signature: string): Uint8Array {
  const bytes = hexToBytes(signature)
  bytes[bytes.length - 1]! ^= 1
  return bytes
}

describe('verification', () => {
  test.each([
    ['round 1000', ROUND_1000],
    ['a later round', LATER],
  ])('a genuine beacon verifies: %s', (_, beacon) => {
    const parsed = parseBeacon(JSON.stringify(beacon), beacon.round)
    expect(parsed.round).toBe(beacon.round)
    expect(bytesToHex(parsed.randomness)).toBe(beacon.randomness)
    expect(bytesToHex(parsed.signature)).toBe(beacon.signature)
  })

  test('a signature for another round fails', () => {
    expect(signatureIsValid(1001, hexToBytes(ROUND_1000.signature))).toBe(false)
  })

  test('a tampered signature is rejected, even with randomness that matches it', () => {
    const signature = tampered(ROUND_1000.signature)
    expect(() => verifyBeacon(1000, signature, sha256(utf8ToBytes('x')))).toThrow(BeaconSignatureInvalidError)
    expect(() => verifyBeacon(1000, signature, sha256(signature))).toThrow(/does not verify/)
  })

  test('the randomness must be the hash of the signature', () => {
    expect(() => verifyBeacon(1000, hexToBytes(ROUND_1000.signature), new Uint8Array(32))).toThrow(/randomness/)
  })

  test.each([
    ['empty', new Uint8Array()],
    ['all zeros', new Uint8Array(48)],
    ['the point at infinity', Uint8Array.of(0xc0, ...new Uint8Array(47))],
    ['a G2-sized value', new Uint8Array(96).fill(1)],
    // x = 4 is on the curve but outside the G1 subgroup (spec §6).
    ['a point outside the G1 subgroup', Uint8Array.of(0x80, ...new Uint8Array(46), 4)],
  ])('a malformed signature is invalid: %s', (_, signature) => {
    expect(signatureIsValid(1000, signature)).toBe(false)
  })

  test.each([['"1000"'], ['1000.5'], ['true'], ['0'], ['-1'], ['18446744073709555712'], ['9007199254740993']])(
    'a relay round must be a safe integer ≥ 1: %s',
    (round) => {
      const body = JSON.stringify(LATER).replace(`"round":${LATER.round}`, `"round":${round}`)
      expect(() => parseBeacon(body, null)).toThrow(/malformed/)
    },
  )

  test('rounds a u64 can’t hold never verify', () => {
    const signature = hexToBytes(ROUND_1000.signature)
    expect(signatureIsValid(2 ** 64 + 1000, signature)).toBe(false)
    expect(signatureIsValid(0, signature)).toBe(false)
  })

  test('a relay answer for another round, or a malformed one, is not a beacon', () => {
    expect(() => parseBeacon(JSON.stringify(ROUND_1000), 1001)).toThrow(/asked for round 1001/)
    expect(() => parseBeacon('{"round": 1000}', 1000)).toThrow(/malformed/)
    expect(() => parseBeacon('not json', 1000)).toThrow(/malformed/)
  })
})

describe('round timing', () => {
  test('rounds follow genesis and the period', () => {
    expect(roundAt(GENESIS_TIME)).toBe(1)
    expect(roundAt(GENESIS_TIME + 2.9)).toBe(1)
    expect(roundAt(GENESIS_TIME + 3)).toBe(2)
    expect(roundTime(1000)).toBe(GENESIS_TIME + 999 * 3)
    expect(roundAt(roundTime(1000))).toBe(1000)
    expect(() => roundAt(GENESIS_TIME - 1)).toThrow(/not started/)
  })

  test('a relay URL names the chain and the round', () => {
    expect(beaconUrl('api.drand.sh', 1000)).toBe(
      'https://api.drand.sh/52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971/public/1000',
    )
  })
})
