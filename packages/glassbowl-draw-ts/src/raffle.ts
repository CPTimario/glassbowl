/** Batch commitments and the replay of a whole raffle from its event log (spec §5 and §9).
 *
 * Replay is how a verifier checks a published raffle: it feeds the frozen entry list and the event
 * log in, and must get the same pools, roots, commitments and winners out as the server did.
 *
 * Events, in log order:
 *
 * - ``commit``: commit to batch ``k`` of round ``R`` against a future drand round.
 * - ``reveal``: the drand round's randomness is out; the batch's winners follow.
 * - ``redraw``: replace one winner of the latest batch with its next alternate.
 * - ``disqualify``: remove an entry from the pool for the rest of a round.
 * - ``void``: cancel the most recent batch that isn't voided yet.
 *
 * A port of the Python reference, ``glassbowl_draw.raffle``; both pass ``vectors/raffle.json``. */

import { sha256 } from '@noble/hashes/sha2.js'
import { bytesToHex, hexToBytes } from '@noble/hashes/utils.js'

import { CanonicalJSONError, MAX_SAFE_INTEGER, canonicalJson } from './canonical.ts'
import { entryLeaf, entryLeafFromHash, leafHash, merkleRootFromHashes } from './merkle.ts'
import { firstPositions } from './sampling.ts'
import { deriveSeed, HASH_SIZE } from './seed.ts'

const GENESIS_HASH = '0'.repeat(64)

export type PriorWinners = 'EXCLUDE' | 'INCLUDE'
export type BatchStatus = 'COMMITTED' | 'REVEALED' | 'VOIDED'
export type ErrorCode =
  | 'INVALID_EVENT'
  | 'OUT_OF_SEQUENCE'
  | 'BEACON_ROUND_NOT_LATER'
  | 'INCONSISTENT_ROUND_SETTINGS'
  | 'POOL_TOO_SMALL'
  | 'UNKNOWN_ENTRY'
  | 'NOT_A_WINNER'
  | 'ALREADY_WON'
  | 'ALTERNATES_EXHAUSTED'

/** An event the raffle's history doesn't allow. ``eventIndex`` is 0-based in the whole log. */
export class ReplayError extends Error {
  readonly code: ErrorCode
  readonly detail: string
  readonly eventIndex: number | null

  constructor(code: ErrorCode, detail: string, eventIndex: number | null = null) {
    super(`${eventIndex === null ? '' : `event ${eventIndex}: `}${code}: ${detail}`)
    this.code = code
    this.detail = detail
    this.eventIndex = eventIndex
  }
}

// --- inputs ------------------------------------------------------------------------------

/** One row of the frozen list: its public ID and either its private columns or the hash they had
 * (``privateHash``, as the public entry list gives it). Both give the same Merkle leaf. */
export type Entry = { id: string; private?: Readonly<Record<string, string>>; privateHash?: string }

export type Commit = {
  type: 'commit'
  round: number
  batch: number
  batchSize: number
  alternates: number
  priorWinners: PriorWinners
  beaconRound: number
}
export type Reveal = { type: 'reveal'; round: number; batch: number; beaconRandomness: Uint8Array }
export type Redraw = { type: 'redraw'; round: number; batch: number; entryId: string; reason: string }
export type Disqualify = { type: 'disqualify'; round: number; entryId: string; reason: string }
export type Void = { type: 'void'; round: number; batch: number; reason: string }
export type Event = Commit | Reveal | Redraw | Disqualify | Void

const FIELDS = new Map<string, { required: string[]; optional: string[] }>([
  ['commit', { required: ['round', 'batch', 'batchSize', 'beaconRound'], optional: ['alternates', 'priorWinners'] }],
  ['reveal', { required: ['round', 'batch', 'beaconRandomness'], optional: [] }],
  ['redraw', { required: ['round', 'batch', 'entryId', 'reason'], optional: [] }],
  ['disqualify', { required: ['round', 'entryId', 'reason'], optional: [] }],
  ['void', { required: ['round', 'batch', 'reason'], optional: [] }],
])
const HASH_HEX = /^[0-9a-f]{64}$/

const invalid = (detail: string) => new ReplayError('INVALID_EVENT', detail)

type JsonObject = Readonly<Record<string, unknown>>

/** A JSON integer. Parse logs with ``parseJson``: plain ``JSON.parse`` turns ``1.0`` into
 * ``1``, which would pass here where the Python reference rejects it. */
function int(data: JsonObject, key: string): number {
  const value = data[key]
  if (typeof value !== 'number' || !Number.isInteger(value)) throw invalid(`${key} must be an integer, got ${JSON.stringify(value)}`)
  return value
}

function str(data: JsonObject, key: string): string {
  const value = data[key]
  if (typeof value !== 'string') throw invalid(`${key} must be a string, got ${JSON.stringify(value)}`)
  if (!value.isWellFormed()) throw invalid(`${key} contains an unpaired surrogate`)
  return value
}

function hash(data: JsonObject, key: string): Uint8Array {
  const value = str(data, key)
  if (!HASH_HEX.test(value)) throw invalid(`${key} must be 64 lowercase hex characters`)
  return hexToBytes(value)
}

function jsonTypeName(value: unknown): string {
  if (value === null) return 'null'
  return Array.isArray(value) ? 'an array' : typeof value
}

/** Build an event from its JSON form, strictly: unknown or missing keys, values of the wrong JSON
 * type and hashes that aren't 64 lowercase hex characters are all ``INVALID_EVENT``. A commit's
 * ``alternates`` defaults to its ``batchSize`` and its ``priorWinners`` to ``EXCLUDE``. */
export function parseEvent(data: unknown): Event {
  if (typeof data !== 'object' || data === null || Array.isArray(data)) {
    throw invalid(`an event must be a JSON object, got ${jsonTypeName(data)}`)
  }
  const object = data as JsonObject
  const kind = object.type
  const fields = typeof kind === 'string' ? FIELDS.get(kind) : undefined
  if (!fields) throw invalid(`unknown event type ${JSON.stringify(kind)}`)
  const keys = Object.keys(object).filter((key) => key !== 'type')
  const missing = fields.required.filter((key) => !keys.includes(key))
  if (missing.length > 0) throw invalid(`${kind} is missing ${JSON.stringify(missing.sort())}`)
  const unknown = keys.filter((key) => !fields.required.includes(key) && !fields.optional.includes(key))
  if (unknown.length > 0) throw invalid(`${kind} has unknown keys ${JSON.stringify(unknown.sort())}`)

  let event: Event
  switch (kind) {
    case 'commit': {
      const batchSize = int(object, 'batchSize')
      const prior = 'priorWinners' in object ? object.priorWinners : 'EXCLUDE'
      if (prior !== 'EXCLUDE' && prior !== 'INCLUDE') {
        throw invalid(`priorWinners must be EXCLUDE or INCLUDE, got ${JSON.stringify(prior)}`)
      }
      event = {
        type: 'commit',
        round: int(object, 'round'),
        batch: int(object, 'batch'),
        batchSize,
        alternates: 'alternates' in object ? int(object, 'alternates') : batchSize,
        priorWinners: prior,
        beaconRound: int(object, 'beaconRound'),
      }
      break
    }
    case 'reveal': {
      const beaconRandomness = hash(object, 'beaconRandomness')
      event = { type: 'reveal', round: int(object, 'round'), batch: int(object, 'batch'), beaconRandomness }
      break
    }
    case 'redraw': {
      const entryId = str(object, 'entryId')
      const reason = str(object, 'reason')
      event = { type: 'redraw', round: int(object, 'round'), batch: int(object, 'batch'), entryId, reason }
      break
    }
    case 'disqualify':
      event = { type: 'disqualify', round: int(object, 'round'), entryId: str(object, 'entryId'), reason: str(object, 'reason') }
      break
    default:
      event = { type: 'void', round: int(object, 'round'), batch: int(object, 'batch'), reason: str(object, 'reason') }
  }
  validateEvent(event)
  return event
}

const MINIMUMS = [
  ['round', 1],
  ['batch', 1],
  ['batchSize', 1],
  ['alternates', 0],
  ['beaconRound', 1],
] as const

/** Check an event's own values, independent of history: rounds, batches and beacon rounds ≥ 1,
 * ``batchSize`` ≥ 1, ``alternates`` ≥ 0, every integer at most 2^53 - 1, and beacon randomness
 * 32 bytes. Throws ``INVALID_EVENT``. */
export function validateEvent(event: Event): void {
  for (const [name, minimum] of MINIMUMS) {
    if (!(name in event)) continue
    const value = (event as Record<string, unknown>)[name]
    if (typeof value !== 'number' || !Number.isInteger(value)) throw invalid(`${name} must be an integer`)
    if (value < minimum || value > MAX_SAFE_INTEGER) throw invalid(`${name} must be between ${minimum} and 2^53 - 1, got ${value}`)
  }
  if (event.type === 'reveal' && event.beaconRandomness.length !== HASH_SIZE) throw invalid(`beacon randomness must be ${HASH_SIZE} bytes`)
}

// --- outputs -----------------------------------------------------------------------------

export type Replacement = { entryId: string; replacedBy: string; reason: string }

export type Commitment = {
  raffleId: string
  round: number
  batch: number
  poolRoot: string
  poolSize: number
  batchSize: number
  alternates: number
  priorWinners: PriorWinners
  beaconRound: number
  prevCommitmentHash: string
}

/** A batch as replayed, in the same JSON shape as ``vectors/raffle.json``. Hashes are hex. */
export type Batch = {
  round: number
  batch: number
  status: BatchStatus
  /** The entry IDs it was drawn from, in list order. */
  pool: string[]
  commitment: Commitment
  commitmentHash: string
  /** Winners then alternates, in drawn order; empty until revealed. */
  sequence: string[]
  /** The winners as they stand after redraws. */
  winners: string[]
  replacements: Replacement[]
  voidReason: string | null
}

/** SHA-256 of the commitment's canonical JSON, as hex. */
export const commitmentHash = (commitment: Commitment): string => bytesToHex(sha256(canonicalJson(commitment)))

const counts = (batch: Batch) => batch.status !== 'VOIDED'

// --- replay ------------------------------------------------------------------------------

/** Replay ``events`` over the frozen ``entries`` and return every batch, in commit order. */
export function replay(raffleId: string, entries: readonly Entry[], events: Iterable<Event>): Batch[] {
  const state = new Replay(raffleId, entries)
  state.extend(events)
  return state.batches
}

/** Replay an event log in its JSON form (parsed with ``parseJson``). Each event is parsed just
 * before it is applied, so a malformed event stops replay at its own index, exactly like an event
 * that breaks a rule. */
export function replayJson(raffleId: string, entries: readonly Entry[], events: Iterable<unknown>): Batch[] {
  const state = new Replay(raffleId, entries)
  state.extendJson(events)
  return state.batches
}

/** A raffle replayed so far, which can be extended with more of its log. */
export class Replay {
  readonly #raffleId: string
  readonly #entries: readonly Entry[]
  readonly #leafHashes: Map<string, Uint8Array>
  readonly #disqualified = new Map<number, Set<string>>()
  readonly batches: Batch[] = []
  /** How many events have been applied. */
  applied = 0

  constructor(raffleId: string, entries: readonly Entry[]) {
    const ids = entries.map((entry) => entry.id)
    if (new Set(ids).size !== ids.length) throw new Error('entry IDs must be unique')
    if (typeof raffleId !== 'string') throw new Error('the raffle ID must be a string')
    try {
      canonicalJson(raffleId)
    } catch (error) {
      if (error instanceof CanonicalJSONError) throw new Error(`the raffle ID isn't valid canonical JSON: ${error.message}`)
      throw error
    }
    this.#raffleId = raffleId
    this.#entries = [...entries]
    this.#leafHashes = new Map(entries.map((entry) => [entry.id, leafHash(leafOf(entry))]))
  }

  extend(events: Iterable<Event>): void {
    this.#extend(events, (event) => event)
  }

  /** Apply events in their JSON form, parsing each just before it is applied. */
  extendJson(events: Iterable<unknown>): void {
    this.#extend(events, parseEvent)
  }

  /** Errors carry the event's index in the whole log. An event that fails leaves this replay
   * part-way through it. */
  #extend<T>(events: Iterable<T>, parse: (event: T) => Event): void {
    for (const event of events) {
      try {
        this.#apply(parse(event))
      } catch (error) {
        if (error instanceof ReplayError) throw new ReplayError(error.code, error.detail, this.applied)
        throw error
      }
      this.applied += 1
    }
  }

  #apply(event: Event): void {
    validateEvent(event) // an event's own values first, then the rules against history
    switch (event.type) {
      case 'commit':
        return this.#commit(event)
      case 'reveal':
        return this.#reveal(event)
      case 'redraw':
        return this.#redraw(event)
      case 'disqualify':
        return this.#disqualify(event)
      case 'void':
        return this.#void(event)
    }
  }

  // -- state helpers

  #counting(): Batch[] {
    return this.batches.filter(counts)
  }

  #currentRound(): number {
    return Math.max(0, ...this.#counting().map((b) => b.round))
  }

  #takenInRound(round: number): Set<string> {
    const taken = new Set<string>()
    for (const b of this.#counting()) {
      if (b.round !== round) continue
      for (const id of b.winners) taken.add(id)
      for (const r of b.replacements) taken.add(r.entryId)
    }
    return taken
  }

  #poolFor(round: number, priorWinners: PriorWinners): string[] {
    const excluded = this.#takenInRound(round)
    for (const id of this.#disqualified.get(round) ?? []) excluded.add(id)
    if (priorWinners === 'EXCLUDE') {
      for (const b of this.#counting()) if (b.round < round) for (const id of b.winners) excluded.add(id)
    }
    return this.#entries.map((entry) => entry.id).filter((id) => !excluded.has(id))
  }

  #latest(round: number, batch: number): Batch {
    return lastBatchIs(this.batches, round, batch)
  }

  #latestCounting(round: number, batch: number): Batch {
    return lastBatchIs(this.#counting(), round, batch)
  }

  // -- events

  #commit(event: Commit): void {
    this.#checkCanCommit(event)
    const pool = this.#poolFor(event.round, event.priorWinners)
    if (pool.length < event.batchSize) {
      throw new ReplayError('POOL_TOO_SMALL', `${pool.length} eligible entries for a batch of ${event.batchSize}`)
    }
    const commitment = this.#commitment(event, pool)
    this.batches.push({
      round: event.round,
      batch: event.batch,
      status: 'COMMITTED',
      pool,
      commitment,
      commitmentHash: commitmentHash(commitment),
      sequence: [],
      winners: [],
      replacements: [],
      voidReason: null,
    })
  }

  /** The sequencing rules a commit must meet before its pool is worked out. */
  #checkCanCommit(event: Commit): void {
    const previous = this.batches.at(-1)
    if (previous?.status === 'COMMITTED') {
      throw new ReplayError('OUT_OF_SEQUENCE', 'the previous batch must be revealed or voided first')
    }
    const current = this.#currentRound()
    const inCurrent = this.#counting().filter((b) => b.round === current).length
    const allowed: [number, number][] = current ? [[current, inCurrent + 1], [current + 1, 1]] : [[1, 1]]
    if (!allowed.some(([r, b]) => r === event.round && b === event.batch)) {
      throw new ReplayError('OUT_OF_SEQUENCE', `expected one of ${JSON.stringify(allowed)}, got [${event.round},${event.batch}]`)
    }
    for (const b of this.#counting()) {
      if (b.round === event.round && b.commitment.priorWinners !== event.priorWinners) {
        throw new ReplayError('INCONSISTENT_ROUND_SETTINGS', `round ${event.round} already uses priorWinners ${b.commitment.priorWinners}`)
      }
    }
    if (previous && event.beaconRound <= previous.commitment.beaconRound) {
      throw new ReplayError('BEACON_ROUND_NOT_LATER', `beacon round ${event.beaconRound} is not after ${previous.commitment.beaconRound}`)
    }
  }

  #commitment(event: Commit, pool: string[]): Commitment {
    const previous = this.batches.at(-1)
    return {
      raffleId: this.#raffleId,
      round: event.round,
      batch: event.batch,
      poolRoot: bytesToHex(merkleRootFromHashes(pool.map((id) => this.#leafHashes.get(id)!))),
      poolSize: pool.length,
      batchSize: event.batchSize,
      alternates: event.alternates,
      priorWinners: event.priorWinners,
      beaconRound: event.beaconRound,
      prevCommitmentHash: previous ? previous.commitmentHash : GENESIS_HASH,
    }
  }

  #reveal(event: Reveal): void {
    const batch = this.#latest(event.round, event.batch)
    if (batch.status !== 'COMMITTED') throw new ReplayError('OUT_OF_SEQUENCE', 'the batch is not awaiting its beacon')
    const { batchSize, alternates } = batch.commitment
    const length = Math.min(batch.pool.length, batchSize + alternates)
    const seed = deriveSeed(event.beaconRandomness, hexToBytes(batch.commitmentHash))
    batch.sequence = firstPositions(seed, batch.pool.length, length).map((i) => batch.pool[i]!)
    batch.winners = batch.sequence.slice(0, batchSize)
    batch.status = 'REVEALED'
  }

  #redraw(event: Redraw): void {
    const batch = this.#latest(event.round, event.batch)
    if (batch.status !== 'REVEALED') throw new ReplayError('OUT_OF_SEQUENCE', 'only a revealed batch can be redrawn')
    const slot = batch.winners.indexOf(event.entryId)
    if (slot < 0) throw new ReplayError('NOT_A_WINNER', `${event.entryId} is not a winner`)
    const next = batch.commitment.batchSize + batch.replacements.length
    if (next >= batch.sequence.length) throw new ReplayError('ALTERNATES_EXHAUSTED', 'no alternates left: void the batch instead')
    const replacement = batch.sequence[next]!
    batch.winners[slot] = replacement
    batch.replacements.push({ entryId: event.entryId, replacedBy: replacement, reason: event.reason })
  }

  #disqualify(event: Disqualify): void {
    if (!this.#leafHashes.has(event.entryId)) throw new ReplayError('UNKNOWN_ENTRY', `no entry ${JSON.stringify(event.entryId)}`)
    if (event.round < this.#currentRound()) throw new ReplayError('OUT_OF_SEQUENCE', `round ${event.round} is over`)
    if (this.#counting().some((b) => b.round === event.round && b.winners.includes(event.entryId))) {
      throw new ReplayError('ALREADY_WON', `${event.entryId} already won: redraw it instead`)
    }
    const set = this.#disqualified.get(event.round) ?? new Set<string>()
    set.add(event.entryId)
    this.#disqualified.set(event.round, set)
  }

  #void(event: Void): void {
    const batch = this.#latestCounting(event.round, event.batch)
    batch.status = 'VOIDED'
    batch.voidReason = event.reason
  }
}

/** The last of ``batches``, which must be round ``round`` batch ``batch``. */
function lastBatchIs(batches: readonly Batch[], round: number, batch: number): Batch {
  const last = batches.at(-1)
  if (!last || last.round !== round || last.batch !== batch) {
    throw new ReplayError('OUT_OF_SEQUENCE', `round ${round} batch ${batch} is not the latest batch`)
  }
  return last
}

function leafOf(entry: Entry): Uint8Array {
  if ((entry.private === undefined) === (entry.privateHash === undefined)) {
    throw new Error('an entry needs exactly one of private and privateHash')
  }
  return entry.privateHash !== undefined ? entryLeafFromHash(entry.id, entry.privateHash) : entryLeaf(entry.id, entry.private!)
}
