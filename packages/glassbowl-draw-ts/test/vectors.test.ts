/** Every file in ``vectors/``, reproduced exactly: the conformance tests of spec §11. */

import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

import { bytesToHex, hexToBytes, utf8ToBytes } from '@noble/hashes/utils.js'
import { describe, expect, test } from 'vitest'

import {
  ALGORITHM,
  CanonicalJSONError,
  canonicalJson,
  deriveSeed,
  entryLeaf,
  firstPositions,
  merkleRoot,
  parseEvent,
  parseJson,
  RandomStream,
  ReplayError,
  replayJson,
  uniform,
  type U64Source,
} from '../src/index.ts'

const VECTORS = join(import.meta.dirname, '../../../vectors')
// oxlint-disable-next-line typescript/no-explicit-any -- vector files are checked against their schemas by the Python suite
const load = (name: string): any => parseJson(readFileSync(join(VECTORS, `${name}.json`), 'utf8'))

test('every vector file is covered here', () => {
  const files = readdirSync(VECTORS).filter((name) => name.endsWith('.json')).sort()
  expect(files).toEqual(['canonical.json', 'merkle.json', 'raffle.json', 'sequence.json'])
  for (const file of files) expect(load(file.replace('.json', '')).algorithm).toBe(ALGORITHM)
})

describe('canonical.json', () => {
  const vectors = load('canonical')
  for (const c of vectors.accept) test(`accepts ${c.name}`, () => {
    expect(bytesToHex(canonicalJson(c.input))).toBe(bytesToHex(utf8ToBytes(c.canonical)))
  })
  for (const c of vectors.reject) test(`rejects ${c.name}`, () => {
    expect(() => canonicalJson(c.input)).toThrow(CanonicalJSONError)
  })
})

describe('merkle.json', () => {
  const vectors = load('merkle')
  for (const [i, c] of vectors.treeHashing.entries()) test(`tree ${i}`, () => {
    expect(bytesToHex(merkleRoot(c.leaves.map((leaf: string) => hexToBytes(leaf))))).toBe(c.root)
  })
  for (const c of vectors.pools) test(`pool of ${c.name}`, () => {
    const leaves = c.entries.map((e: { id: string; private: Record<string, string> }) => entryLeaf(e.id, e.private))
    if (c.leaves) expect(leaves.map(bytesToHex)).toEqual(c.leaves)
    expect(bytesToHex(merkleRoot(leaves))).toBe(c.root)
  })
})

/** Hands out fixed values, as ``uniform`` vectors give them. */
class Fixed implements U64Source {
  readonly values: bigint[]
  constructor(values: string[]) {
    this.values = values.map(BigInt)
  }
  nextU64(): bigint {
    const value = this.values.shift()
    if (value === undefined) throw new Error('ran out of values')
    return value
  }
}

describe('sequence.json', () => {
  const vectors = load('sequence')
  for (const [i, c] of vectors.uniform.entries()) test(`uniform case ${i} (n = ${c.n})`, () => {
    const source = new Fixed(c.u64s)
    expect(uniform(source, BigInt(c.n)).toString()).toBe(c.result)
    expect(source.values).toEqual([]) // every value given was needed
  })
  for (const [i, c] of vectors.draws.entries()) test(`draw ${i}`, () => {
    const seed = deriveSeed(hexToBytes(c.beaconRandomness), hexToBytes(c.commitmentHash))
    expect(bytesToHex(seed)).toBe(c.seed)
    const blocks = new RandomStream(seed)
    expect(c.blocks.map(() => bytesToHex(blocks.nextBlock()))).toEqual(c.blocks)
    const values = new RandomStream(seed)
    expect(c.u64s.map(() => values.nextU64().toString())).toEqual(c.u64s)
    for (const order of c.orders) {
      expect(firstPositions(seed, order.poolSize, order.positions.length)).toEqual(order.positions)
    }
  })
})

describe('raffle.json', () => {
  const vectors = load('raffle')
  for (const c of vectors.cases) test(c.name, () => {
    if (c.error) {
      let error: unknown
      try {
        replayJson(vectors.raffleId, vectors.entries, c.events)
      } catch (caught) {
        error = caught
      }
      expect(error).toBeInstanceOf(ReplayError)
      expect({ eventIndex: (error as ReplayError).eventIndex, code: (error as ReplayError).code }).toEqual(c.error)
    } else {
      expect(replayJson(vectors.raffleId, vectors.entries, c.events)).toEqual(c.batches)
    }
  })
  for (const c of vectors.invalidEvents) test(`invalid event: ${c.name}`, () => {
    expect(() => parseEvent(c.event)).toThrow(expect.objectContaining({ code: 'INVALID_EVENT' }))
  })
})
