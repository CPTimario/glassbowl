/** What the vectors can't say: JavaScript values that JSON has no word for, and how replay
 * reports errors. */

import { expect, test } from 'vitest'

import {
  CanonicalJSONError,
  canonicalJson,
  entryLeafFromHash,
  merkleRoot,
  type NonIntegerNumber,
  parseEvent,
  parseJson,
  privateColumnsHash,
  Replay,
  ReplayError,
  replayJson,
  u64be,
} from '../src/index.ts'

test('canonical JSON refuses values JSON would drop or mangle', () => {
  const refused = [
    undefined,
    { a: undefined },
    [1, undefined],
    new Date(0),
    new Map(),
    1n,
    Number.NaN,
    () => 1,
    { s: '\ud800' },
    { '\udc00': 1 },
    Object.assign([1], { toJSON: () => 'x' }),
    { toJSON: () => 'x' },
  ]
  for (const value of refused) expect(() => canonicalJson(value)).toThrow(CanonicalJSONError)
})

test('canonical JSON takes what JSON.parse and literals make', () => {
  const text = (value: unknown) => new TextDecoder().decode(canonicalJson(value))
  expect(text(Object.assign(Object.create(null), { b: 1, a: 2 }))).toBe('{"a":2,"b":1}')
  expect(text(JSON.parse('{"__proto__": 1}'))).toBe('{"__proto__":1}')
  expect(text({ zero: -0 })).toBe('{"zero":0}')
})

test('numbers written with a fraction or exponent are not integers', () => {
  const parsed = parseJson('[1, -0, 1.0, 1e2, 100.000, -0.0, 1.5]') as unknown[]
  expect(parsed.slice(0, 2)).toEqual([1, -0])
  expect(parsed.slice(2).map((n) => (n as NonIntegerNumber).source)).toEqual(['1.0', '1e2', '100.000', '-0.0', '1.5'])
  expect(() => canonicalJson(parsed[2])).toThrow(CanonicalJSONError)
  const log = parseJson('[{"type": "commit", "round": 1, "batch": 1, "batchSize": 1, "beaconRound": 5}, {"type": "reveal", "round": 1.0, "batch": 1, "beaconRandomness": "' + 'ab'.repeat(32) + '"}]')
  expect(() => replayJson('r', ENTRIES, log as unknown[])).toThrow(expect.objectContaining({ code: 'INVALID_EVENT', eventIndex: 1 }))
})

test('u64be refuses anything a u64 can’t hold', () => {
  expect(() => u64be(-1)).toThrow(RangeError)
  expect(() => u64be(2n ** 64n)).toThrow(RangeError)
  expect(() => u64be(2 ** 53)).toThrow(RangeError)
  expect(Array.from(u64be(2n ** 64n - 1n))).toEqual(new Array(8).fill(255))
})

test('event keys that name Object’s own properties are just unknown keys', () => {
  const commit = { type: 'commit', round: 1, batch: 1, batchSize: 1, beaconRound: 5 }
  for (const event of [JSON.parse('{"type": "__proto__"}'), { type: 'constructor' }, JSON.parse(`{"type": "commit", "round": 1, "batch": 1, "batchSize": 1, "beaconRound": 5, "__proto__": 1}`), { ...commit, constructor: 1 }]) {
    expect(() => parseEvent(event)).toThrow(expect.objectContaining({ code: 'INVALID_EVENT' }))
  }
})

test('an empty pool has no root', () => {
  expect(() => merkleRoot([])).toThrow(/no entries/)
})

test('a leaf from a stored hash needs 64 lowercase hex characters', () => {
  expect(() => entryLeafFromHash('E-1', 'AB'.repeat(32))).toThrow(/64 lowercase hex/)
})

const ENTRIES = ['E-1', 'E-2', 'E-3'].map((id) => ({ id, private: { name: id } }))

test('raffle inputs that break the rules are refused before replay starts', () => {
  expect(() => new Replay('r', [ENTRIES[0]!, ENTRIES[0]!])).toThrow(/unique/)
  expect(() => new Replay('\ud800', ENTRIES)).toThrow(/raffle ID/)
  expect(() => new Replay('r', [{ id: 'E-1' }])).toThrow(/exactly one/)
})

test('an entry with its private columns and one with their hash make the same commitment', () => {
  const commit = [{ type: 'commit', round: 1, batch: 1, batchSize: 1, beaconRound: 5 }]
  const [withColumns] = replayJson('r', ENTRIES, commit)
  const fromHashes = ENTRIES.map((e) => ({ id: e.id, privateHash: privateColumnsHash(e.private) }))
  expect(replayJson('r', fromHashes, commit)[0]!.commitmentHash).toBe(withColumns!.commitmentHash)
})

test('a replay can be extended, and errors give the index in the whole log', () => {
  const state = new Replay('r', ENTRIES)
  state.extendJson([{ type: 'commit', round: 1, batch: 1, batchSize: 1, beaconRound: 5 }])
  expect(state.applied).toBe(1)
  let error: unknown
  try {
    state.extendJson([{ type: 'void', round: 2, batch: 1, reason: 'x' }])
  } catch (caught) {
    error = caught
  }
  expect(error).toBeInstanceOf(ReplayError)
  expect((error as ReplayError).eventIndex).toBe(1)
  expect((error as ReplayError).message).toBe('event 1: OUT_OF_SEQUENCE: round 2 batch 1 is not the latest batch')
})
