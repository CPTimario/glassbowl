/** Turning a seed into an ordering of the pool, without bias.
 *
 * 1. Stream: block ``i`` is ``HMAC-SHA256(key=seed, msg=u64be(i))`` for i = 0, 1, 2…; each block is
 *    read as four big-endian u64 values.
 * 2. ``uniform(n)``: take the next u64 ``x``; reject it and take another while
 *    ``x >= 2^64 - (2^64 mod n)``; return ``x mod n``. Rejection removes modulo bias.
 * 3. Order: a partial Fisher-Yates shuffle over the pool in leaf order. For position p = 0, 1, …:
 *    ``j = p + uniform(len - p)``, swap p and j, emit the entry at p. Positions are produced lazily,
 *    so drawing k winners consumes only what k positions need.
 *
 * 64-bit values are bigints: a number loses them past 2^53. */

import { hmac } from '@noble/hashes/hmac.js'
import { sha256 } from '@noble/hashes/sha2.js'

const U64_RANGE = 1n << 64n

/** Anything that yields unsigned 64-bit integers on demand. */
export interface U64Source {
  nextU64(): bigint
}

/** ``x`` as 8 bytes, unsigned, big-endian. Throws for anything outside a u64, which
 * ``setBigUint64`` would wrap around silently, and for numbers past 2^53, already rounded. */
export function u64be(x: bigint | number): Uint8Array {
  if (typeof x === 'number' && !Number.isSafeInteger(x)) throw new RangeError(`${x} is not a safe integer`)
  const value = BigInt(x)
  if (value < 0n || value >= U64_RANGE) throw new RangeError(`${x} is outside a u64`)
  const bytes = new Uint8Array(8)
  new DataView(bytes.buffer).setBigUint64(0, value)
  return bytes
}

/** The HMAC-SHA256 counter stream for one seed. */
export class RandomStream implements U64Source {
  readonly #seed: Uint8Array
  #blockIndex = 0n
  #buffer: bigint[] = []

  constructor(seed: Uint8Array) {
    this.#seed = seed
  }

  /** The next 32-byte block. Consumes the block whole, without touching buffered values. */
  nextBlock(): Uint8Array {
    const block = hmac(sha256, this.#seed, u64be(this.#blockIndex))
    this.#blockIndex += 1n
    return block
  }

  nextU64(): bigint {
    if (this.#buffer.length === 0) {
      const block = this.nextBlock()
      const view = new DataView(block.buffer, block.byteOffset, block.byteLength)
      this.#buffer = [0, 8, 16, 24].map((offset) => view.getBigUint64(offset))
    }
    return this.#buffer.shift()!
  }
}

/** A uniformly distributed integer in ``[0, n)``, by rejection sampling. */
export function uniform(source: U64Source, n: bigint): bigint {
  if (n < 1n) throw new Error(`n must be at least 1, got ${n}`)
  const limit = U64_RANGE - (U64_RANGE % n)
  for (;;) {
    const x = source.nextU64()
    if (x < limit) return x % n
  }
}

/** The pool's entries in drawn order, lazily (partial Fisher-Yates). */
export function* drawOrder<T>(pool: readonly T[], source: U64Source): Generator<T> {
  const order = [...pool]
  for (let position = 0; position < order.length; position++) {
    const chosen = position + Number(uniform(source, BigInt(order.length - position)))
    ;[order[position], order[chosen]] = [order[chosen]!, order[position]!]
    yield order[position]!
  }
}

/** Leaf indices of the first ``count`` drawn positions of a pool of ``poolSize`` entries. */
export function firstPositions(seed: Uint8Array, poolSize: number, count: number): number[] {
  if (!(Number.isInteger(count) && count >= 0 && count <= poolSize)) {
    throw new Error(`count must be between 0 and ${poolSize}, got ${count}`)
  }
  const order = drawOrder(Array.from({ length: poolSize }, (_, i) => i), new RandomStream(seed))
  const positions: number[] = []
  for (let i = 0; i < count; i++) positions.push(order.next().value as number)
  return positions
}
