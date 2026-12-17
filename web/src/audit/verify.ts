import {
  type Batch,
  type Beacon,
  beaconUrl,
  bytesToHex,
  CanonicalJSONError,
  canonicalJson,
  concatBytes,
  entryLeafFromHash,
  hexToBytes,
  leafHash,
  merkleRootFromHashes,
  parseBeacon,
  RELAYS,
  ReplayError,
  replayJson,
  roundTime,
  sha256,
  verifyBeacon,
} from 'glassbowl-draw'

import type { PublicEntry, PublicResult } from '../public/publicApi'
import { formatBeacon } from './record'

/** Checking an event's draws in the browser (issue #25), from its audit bundle and drand alone:
 *
 * 1. the bundle is this event's (the ID in the page's address, the one the QR code carries);
 * 2. the audit log's hash chain is intact;
 * 3. the entry list is the one locked in before the first draw (each leaf, and the root);
 * 4. the draw events are the ones in the audit log;
 * 5. replaying them with ``glassbowl-draw`` gives every published commitment, status and winner,
 *    and each batch was locked in before its random number existed;
 * 6. each random number is drand's own, fetched from drand's relays and checked against drand's
 *    public key (the signature in the bundle is checked too, and instead when no relay answers);
 * 7. the results this page shows are the bundle's, where both are about the same record.
 *
 * It stops at the first thing that doesn't match and says what it was, in plain words.
 *
 * What it can't show alone: a whole log rewritten after the event, or its end cut off and
 * re-written, still links up and replays. Only a head seen earlier catches those, so the verdict
 * names the record it checked and its hash, to compare with one shown at the event. */

export const BUNDLE_FORMAT = 'glassbowl-bundle/v1'
const ALGORITHM = 'glassbowl-draw/v1'
const GENESIS = '0'.repeat(64)
const RELAY_TIMEOUT_MS = 5000
const BEACONS_AT_ONCE = 4
/** How far before its drand round a reveal may be logged: the server's clock can be a little
 * behind drand's. A commit gets no such allowance: it must come before its round. */
const REVEAL_CLOCK_SLACK_MS = 5000

type AuditRow = { seq: number; type: string; at: string; payload: Record<string, unknown>; prevHash: string; hash: string }
type BundleBatch = Omit<PublicResult, 'seq'> & { beacon: { round: number; randomness: string; signature: string } | null }

/** The bundle as ``/public/events/{id}/bundles/{upto}`` serves it. */
export type Bundle = {
  format: string
  algorithm: string
  event: string
  raffleId: string
  upto: number
  entries: { count: number; poolRoot: string; list: PublicEntry[] } | null
  draws: unknown[]
  batches: BundleBatch[]
  audit: AuditRow[]
}

/** One commitment as checked: what it said, so the page can tell when it has changed since. */
export type BatchCheck = {
  round: number
  batch: number
  state: 'checked' | 'mismatch' | 'unchecked'
  commitmentHash: string
  status: string
  winners: string[]
  redraws: number
}

/** The first difference, side by side: "3rd winner of the batch · Published E-1277 · Re-run here
 * E-1301". */
export type Difference = { label: string; published: string; rerun: string; note: string }

/** Where the check has got to, for the screen. */
export type Progress =
  | { step: 'audit' | 'entries' | 'beacons' }
  | { step: 'batches'; done: number; total: number }

export type Summary = { batches: number; winners: number; redraws: number; voids: number; beacons: number }

export type Verdict = {
  ok: boolean
  /** The check couldn't finish for a reason that says nothing about the draws (an error in this
   * browser, say): not a mismatch. */
  inconclusive: boolean
  /** What didn't match, in plain words; ``null`` when everything did. */
  problem: string | null
  /** The batch the first difference is in (an index into ``batches``), if it's in one. */
  at: number | null
  difference: Difference | null
  /** What was checked, for "6 batches, 17 winners". */
  summary: Summary
  /** Every commitment in the bundle, in order, voided ones included. */
  batches: BatchCheck[]
  /** The audit record the bundle goes up to, and its hash: the head to compare with one shown
   * earlier. */
  upto: number
  head: string | null
  /** Where the random numbers were checked: drand's relays, the signatures in the bundle (no
   * relay answered), or some of each. */
  beacons: 'drand' | 'bundle' | 'mixed' | 'none'
}

export type Options = {
  /** The results this page shows, in index order (``undefined`` where one isn't loaded). */
  published?: readonly (PublicResult | undefined)[]
  /** How to reach drand's relays; the page's ``fetch`` by default. */
  fetch?: typeof fetch
  /** Where the check has got to, for the screen. */
  onProgress?: (progress: Progress) => void
  /** Genuine beacons already fetched, by round. They never change, so the page keeps one for its
   * lifetime and a check after the next batch fetches only the new round. */
  beacons?: Map<number, Beacon>
}

class Mismatch extends Error {
  readonly at: number | null
  readonly difference: Difference | null

  /** ``at`` is the index of the batch it's about, if any. */
  constructor(problem: string, at: number | null = null, difference: Difference | null = null) {
    super(problem)
    this.at = at
    this.difference = difference
  }
}

/** Checks ``bundle`` as the record of event ``eventId``, end to end. Never throws: the verdict
 * says what's wrong. */
export async function verifyBundle(eventId: string, bundle: Bundle, options: Options = {}): Promise<Verdict> {
  const progress = options.onProgress ?? (() => {})
  const summary: Summary = { batches: 0, winners: 0, redraws: 0, voids: 0, beacons: 0 }
  let batches: BatchCheck[] = []
  let beacons: Verdict['beacons'] = 'none'
  const upto = typeof bundle?.upto === 'number' ? bundle.upto : 0
  const head = Array.isArray(bundle?.audit) ? (bundle.audit.at(-1)?.hash ?? null) : null
  const verdict = (rest: Pick<Verdict, 'ok' | 'inconclusive' | 'problem' | 'at' | 'difference'>): Verdict => ({
    ...rest,
    summary,
    batches,
    upto,
    head,
    beacons,
  })
  try {
    checkShape(bundle)
    batches = bundle.batches.map((b) => ({
      round: b.round,
      batch: b.batch,
      state: 'unchecked',
      commitmentHash: b.commitmentHash,
      status: b.status,
      winners: b.winners,
      redraws: b.replacements.length,
    }))
    if (bundle.event !== eventId || bundle.raffleId !== eventId) {
      throw new Mismatch('This record is for a different event from the one at this address.')
    }
    progress({ step: 'audit' })
    checkChain(bundle)
    progress({ step: 'entries' })
    const entries = checkEntries(bundle)
    checkDraws(bundle)
    const replayed = replay(bundle, entries)
    if (replayed.length !== batches.length) {
      throw new Mismatch(`The record lists ${batches.length} batches, but its draw log makes ${replayed.length}.`)
    }
    progress({ step: 'beacons' })
    const fetched = await drandBeacons(replayed, options.fetch ?? fetch.bind(globalThis), options.beacons ?? genuineBeacons)
    const sources = new Set<'drand' | 'bundle'>()
    for (const [i, batch] of replayed.entries()) {
      progress({ step: 'batches', done: i, total: replayed.length })
      checkBatch(bundle, i, batch, fetched, sources)
      checkPublished(options.published?.[i], batch, i, lastRecordAbout(bundle, i))
      batches[i]!.state = 'checked'
      summary.batches += 1
      if (batch.status === 'REVEALED') summary.winners += batch.winners.length
      if (batch.status === 'VOIDED') summary.voids += 1
      summary.redraws += batch.replacements.length
      if (revealOf(bundle, i)) summary.beacons += 1
      beacons = sources.size === 2 ? 'mixed' : sources.size === 1 ? [...sources][0]! : 'none'
      await yieldToScreen() // let the screen show each batch as it's checked
    }
    return verdict({ ok: true, inconclusive: false, problem: null, at: null, difference: null })
  } catch (error) {
    if (!(error instanceof Mismatch)) {
      const reason = error instanceof Error ? error.message : String(error)
      return verdict({ ok: false, inconclusive: true, problem: `The check couldn’t finish on this device (${reason}).`, at: null, difference: null })
    }
    if (error.at !== null && batches[error.at]) batches[error.at]!.state = 'mismatch'
    return verdict({ ok: false, inconclusive: false, problem: error.message, at: error.at, difference: error.difference })
  }
}

// --- the bundle's shape ---------------------------------------------------------------------

function checkShape(bundle: Bundle): void {
  if (!isObject(bundle)) throw new Mismatch('This isn’t a record this page can read.')
  if (bundle.format !== BUNDLE_FORMAT || bundle.algorithm !== ALGORITHM) {
    throw new Mismatch(`This record is in a format this page can’t check (${String(bundle.format)}).`)
  }
  const fine =
    typeof bundle.event === 'string' &&
    typeof bundle.raffleId === 'string' &&
    isInteger(bundle.upto) &&
    Array.isArray(bundle.audit) &&
    bundle.audit.every(isAuditRecord) &&
    Array.isArray(bundle.draws) &&
    Array.isArray(bundle.batches) &&
    bundle.batches.every(isBatch) &&
    'entries' in bundle &&
    (bundle.entries === null || isEntries(bundle.entries))
  if (!fine) throw new Mismatch('This record is incomplete or malformed: it can’t be checked.')
}

/* The shape every verifier holds a bundle to, the same in glassbowl-verify (``verify.py``), so
 * an odd field gets the same verdict from both: integers are never booleans or fractions, and
 * times are UTC, ``YYYY-MM-DDTHH:MM:SS[.ffffff]Z``, and real dates. */

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)
const isInteger = (value: unknown): value is number => typeof value === 'number' && Number.isSafeInteger(value)
const isText = (value: unknown): value is string => typeof value === 'string'
const isTextList = (value: unknown) => Array.isArray(value) && value.every(isText)
const TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z$/

/** A UTC time a verifier reads the same everywhere: ``Date.parse`` would also take local times
 * and roll 30 February over into March. */
export function isTime(value: unknown): value is string {
  if (!isText(value) || !TIME.test(value)) return false
  const ms = Date.parse(value)
  return !Number.isNaN(ms) && new Date(ms).toISOString().slice(0, 19) === value.slice(0, 19)
}

const isAuditRecord = (r: unknown) =>
  isObject(r) &&
  isInteger(r.seq) &&
  isText(r.type) &&
  isTime(r.at) &&
  isObject(r.payload) &&
  isText(r.prevHash) &&
  isText(r.hash)

const isBeaconCopy = (b: unknown) =>
  b === null || (isObject(b) && isInteger(b.round) && isText(b.randomness) && isText(b.signature))

const isBatch = (b: unknown) =>
  isObject(b) &&
  isInteger(b.round) &&
  isInteger(b.batch) &&
  isText(b.status) &&
  isObject(b.commitment) &&
  isText(b.commitmentHash) &&
  'beacon' in b &&
  isBeaconCopy(b.beacon) &&
  isTextList(b.winners) &&
  Array.isArray(b.replacements) &&
  b.replacements.every(isObject) &&
  'voidReason' in b &&
  (b.voidReason === null || isText(b.voidReason))

const isEntries = (e: unknown) =>
  isObject(e) &&
  isInteger(e.count) &&
  isText(e.poolRoot) &&
  Array.isArray(e.list) &&
  e.list.every((x) => isObject(x) && isText(x.id) && isText(x.privateHash) && isText(x.leafHash))

// --- the audit log ------------------------------------------------------------------------

/** ``hash_n = SHA-256(prevHash ‖ JCS({eventId, seq, type, at, payload}))``, as the server's
 * ``audit/chain.py`` defines it. */
function checkChain(bundle: Bundle): void {
  let previous = GENESIS
  for (const [i, record] of bundle.audit.entries()) {
    const where = `Audit record ${i + 1}`
    if (record.seq !== i + 1) throw new Mismatch(`${where} is missing: the log jumps to record ${record.seq}.`)
    if (record.prevHash !== previous) throw new Mismatch(`${where} doesn’t link to the record before it.`)
    let hash: string
    try {
      const body = canonicalJson({ eventId: bundle.event, seq: record.seq, type: record.type, at: record.at, payload: record.payload })
      hash = bytesToHex(sha256(concatBytes(hexToBytes(record.prevHash), body)))
    } catch (error) {
      if (error instanceof CanonicalJSONError) throw new Mismatch(`${where} (${record.type}) holds values a record can’t have.`)
      throw error
    }
    if (hash !== record.hash) throw new Mismatch(`${where} (${record.type}) has been changed: its fingerprint doesn’t match what it says.`)
    previous = record.hash
  }
  if (bundle.audit.at(-1)?.seq !== bundle.upto) throw new Mismatch(`The record says it goes up to audit record ${bundle.upto}, but it doesn’t.`)
}

// --- the entry list -----------------------------------------------------------------------

function checkEntries(bundle: Bundle): { id: string; privateHash: string }[] {
  const frozen = bundle.audit.filter((r) => r.type === 'entries.frozen')
  const firstDraw = bundle.audit.find((r) => r.type.startsWith('draw.'))
  if (frozen.length > 1) throw new Mismatch('The audit log locks in the entry list more than once.')
  const locked = frozen[0]
  if (!locked || !bundle.entries) {
    if (firstDraw) throw new Mismatch('There were draws, but the record has no locked-in entry list.')
    return []
  }
  if (firstDraw && firstDraw.seq < locked.seq) throw new Mismatch('The entry list was locked in after the first draw.')
  const { list, count, poolRoot } = bundle.entries
  if (locked.payload.count !== count || locked.payload.poolRoot !== poolRoot || list.length !== count) {
    throw new Mismatch('The entry list isn’t the one the audit log says was locked in.')
  }
  const hashes = list.map((entry) => {
    let leaf: string
    try {
      leaf = bytesToHex(leafHash(entryLeafFromHash(entry.id, entry.privateHash)))
    } catch {
      throw new Mismatch(`Entry ${String(entry.id)} isn’t a valid entry.`)
    }
    if (leaf !== entry.leafHash) throw new Mismatch(`Entry ${entry.id} doesn’t match its fingerprint.`)
    return hexToBytes(leaf)
  })
  if (hashes.length > 0 && bytesToHex(merkleRootFromHashes(hashes)) !== poolRoot) {
    throw new Mismatch('The entry list doesn’t match the fingerprint locked in before the draws: an entry was changed, added or removed.')
  }
  return list.map((entry) => ({ id: entry.id, privateHash: entry.privateHash }))
}

// --- the draw log and its replay ----------------------------------------------------------

const drawRecords = (bundle: Bundle) => bundle.audit.filter((r) => r.type.startsWith('draw.'))

/** The bundle's draw events are the ``event`` of each ``draw.*`` audit record, in order. */
function checkDraws(bundle: Bundle): void {
  const logged = drawRecords(bundle)
  if (logged.length !== bundle.draws.length) throw new Mismatch('The draw log and the audit log don’t list the same draws.')
  for (const [i, record] of logged.entries()) {
    if (!sameJson(record.payload.event, bundle.draws[i])) {
      throw new Mismatch(`Draw ${i + 1} in the draw log isn’t the one in audit record ${record.seq}.`)
    }
  }
}

function replay(bundle: Bundle, entries: { id: string; privateHash: string }[]): Batch[] {
  try {
    return replayJson(bundle.raffleId, entries, bundle.draws)
  } catch (error) {
    if (error instanceof ReplayError && error.eventIndex !== null) {
      const record = drawRecords(bundle)[error.eventIndex]
      throw new Mismatch(`Audit record ${record?.seq ?? '?'} breaks the draw rules (${error.code}): it couldn’t have happened.`)
    }
    throw new Mismatch(`The draws couldn’t be re-run: ${error instanceof Error ? error.message : String(error)}`)
  }
}

function checkBatch(bundle: Bundle, i: number, replayed: Batch, beacons: Map<number, Beacon>, sources: Set<'drand' | 'bundle'>): void {
  const published = bundle.batches[i]!
  const name = batchName(replayed)
  const commit = recordsAbout(bundle, i).find((r) => r.type === 'draw.commit')
  if (!sameJson(published.commitment, replayed.commitment) || published.commitmentHash !== replayed.commitmentHash) {
    throw new Mismatch(`${name}: what was locked in isn’t what re-running the draws gives.`, i)
  }
  if (commit?.payload.commitmentHash !== replayed.commitmentHash) throw new Mismatch(`${name}: the audit log locked in something else.`, i)
  const round = replayed.commitment.beaconRound
  if (!(Date.parse(commit.at) < roundTime(round) * 1000)) {
    throw new Mismatch(`${name} was locked in after drand’s round ${round} was already out, so its random number was known.`, i)
  }
  if (published.status !== replayed.status) {
    throw new Mismatch(`${name}: the record says ${words(published.status)}, but re-running the draws says ${words(replayed.status)}.`, i)
  }
  if (!sameJson(published.winners, replayed.winners)) {
    throw new Mismatch(
      `${name}: the published winners are ${list(published.winners)}; re-running the draw gives ${list(replayed.winners)}.`,
      i,
      winnersDifference(published.winners, replayed),
    )
  }
  if (!sameJson(published.replacements, replayed.replacements) || published.voidReason !== replayed.voidReason) {
    throw new Mismatch(`${name}: its redraws or void aren’t the ones in the audit log.`, i)
  }

  const reveal = revealOf(bundle, i)
  if (!reveal) return
  if (Date.parse(reveal.at) < roundTime(round) * 1000 - REVEAL_CLOCK_SLACK_MS) {
    throw new Mismatch(`${name} was revealed before drand’s round ${round} came out.`, i)
  }
  const used = reveal.beaconRandomness
  const copy = published.beacon
  if (copy && copy.round !== round) throw new Mismatch(`${name}: the record’s copy of drand’s beacon is for another round.`, i)
  const fromDrand = beacons.get(round)
  // The bundle's own copy of drand's signature has to be genuine too: an exported bundle is
  // meant to verify offline.
  if (copy && fromDrand && copy.signature !== bytesToHex(fromDrand.signature)) {
    throw new Mismatch(`${name}: the record’s copy of drand’s signature for round ${round} isn’t drand’s.`, i)
  }
  const genuine = fromDrand ?? (copy ? signedInBundle(copy, round) : null)
  if (!genuine) throw new Mismatch(`${name}: drand’s round ${round} couldn’t be confirmed, and the record’s copy isn’t signed by drand.`, i)
  sources.add(fromDrand ? 'drand' : 'bundle')
  if (bytesToHex(genuine.randomness) !== used || copy?.randomness !== used) {
    throw new Mismatch(`${name}: the random number used isn’t drand’s round ${round}.`, i, {
      label: 'Random number',
      published: shortHex(used),
      rerun: shortHex(bytesToHex(genuine.randomness)),
      note: `drand’s round ${formatBeacon(round)} is a different number, so this batch wasn’t drawn with the random number it was locked in to.`,
    })
  }
}

/** The page's own copy of a result must agree with the bundle. A result is the batch as of one
 * record (``seq``) and the bundle is as of ``upto``: when they're about different records, one is
 * newer, and only the commitment is compared (the page offers to check again instead). */
function checkPublished(result: PublicResult | undefined, replayed: Batch, i: number, lastSeq: number): void {
  if (!result) return
  const name = batchName(replayed)
  if (result.commitmentHash !== replayed.commitmentHash) throw new Mismatch(`${name}: this page shows a different batch from the record.`, i)
  if (result.seq !== lastSeq) return
  if (result.status !== replayed.status) {
    throw new Mismatch(`${name}: this page says ${words(result.status)}, but the record says ${words(replayed.status)}.`, i)
  }
  if (!sameJson(result.winners, replayed.winners)) {
    throw new Mismatch(
      `${name}: this page shows ${list(result.winners)}, but the record’s draw gives ${list(replayed.winners)}.`,
      i,
      winnersDifference(result.winners, replayed),
    )
  }
  if (!sameJson(result.replacements, replayed.replacements)) throw new Mismatch(`${name}: this page shows other redraws than the record.`, i)
}

// --- drand ----------------------------------------------------------------------------------

/** Genuine beacons never change: one fetch per round, for the page's lifetime. */
const genuineBeacons = new Map<number, Beacon>()

/** Drand's beacon for every round a batch was revealed with, from its relays, checked against
 * drand's public key. Rounds no relay answers for are left out; once one round has failed on
 * every relay, drand is taken to be out of reach (a blocked network) and the rest aren't tried. */
async function drandBeacons(batches: Batch[], fetcher: typeof fetch, known: Map<number, Beacon>): Promise<Map<number, Beacon>> {
  const rounds = [...new Set(batches.filter((b) => b.sequence.length > 0).map((b) => b.commitment.beaconRound))]
  const wanted = rounds.filter((round) => !known.has(round))
  let unreachable = false
  for (let i = 0; i < wanted.length && !unreachable; i += BEACONS_AT_ONCE) {
    await Promise.all(
      wanted.slice(i, i + BEACONS_AT_ONCE).map(async (round) => {
        const beacon = await fromRelays(round, fetcher)
        if (beacon) known.set(round, beacon)
        else unreachable = true
      }),
    )
  }
  return new Map(rounds.flatMap((round) => (known.has(round) ? [[round, known.get(round)!] as const] : [])))
}

/** The round from the first relay that serves a genuine copy, asking them all at once. */
async function fromRelays(round: number, fetcher: typeof fetch): Promise<Beacon | null> {
  const ask = async (relay: string) => {
    const response = await fetcher(beaconUrl(relay, round), { signal: AbortSignal.timeout(RELAY_TIMEOUT_MS) })
    if (!response.ok) throw new Error(`relay answered ${response.status}`)
    return parseBeacon(await response.text(), round) // a relay can withhold, never forge
  }
  try {
    return await Promise.any(RELAYS.map(ask))
  } catch {
    return null
  }
}

function signedInBundle(beacon: NonNullable<BundleBatch['beacon']>, round: number): Beacon | null {
  try {
    return verifyBeacon(round, hexToBytes(beacon.signature), hexToBytes(beacon.randomness))
  } catch {
    return null
  }
}

/** The audit records about the ``index``-th commitment: its commit and everything up to the next
 * commit (reveal, redraws, void). Batch numbers repeat after a void, so it's by position. */
function recordsAbout(bundle: Bundle, index: number): AuditRow[] {
  const draws = drawRecords(bundle)
  const commits = draws.flatMap((record, at) => (record.type === 'draw.commit' ? [at] : []))
  const from = commits[index]
  if (from === undefined) return []
  return draws.slice(from, commits[index + 1] ?? draws.length).filter((r) => r.type !== 'draw.disqualify')
}

const lastRecordAbout = (bundle: Bundle, index: number) => recordsAbout(bundle, index).at(-1)?.seq ?? 0

/** The ``index``-th batch's reveal, with when it was logged; ``undefined`` if it never used its
 * random number. */
function revealOf(bundle: Bundle, index: number): { beaconRandomness: string; at: string } | undefined {
  const record = recordsAbout(bundle, index).find((r) => r.type === 'draw.reveal')
  const event = record?.payload.event as { beaconRandomness?: unknown } | undefined
  return record && typeof event?.beaconRandomness === 'string' ? { beaconRandomness: event.beaconRandomness, at: record.at } : undefined
}

// --- helpers ------------------------------------------------------------------------------

function sameJson(a: unknown, b: unknown): boolean {
  try {
    return bytesToHex(canonicalJson(nullFree(a))) === bytesToHex(canonicalJson(nullFree(b)))
  } catch (error) {
    if (error instanceof CanonicalJSONError) return false
    throw error
  }
}

/** Canonical JSON refuses ``null``; for comparing, it's a value like any other. */
function nullFree(value: unknown): unknown {
  if (value === null) return { '\u0000null': true }
  if (Array.isArray(value)) return value.map(nullFree)
  if (typeof value === 'object' && value !== undefined) {
    return Object.fromEntries(Object.entries(value as object).map(([k, v]) => [k, nullFree(v)]))
  }
  return value
}

/** The first winner that differs, side by side. */
function winnersDifference(published: readonly string[], replayed: Batch): Difference {
  const k = Math.max(0, [...published, ...replayed.winners].findIndex((_, j) => published[j] !== replayed.winners[j]))
  return {
    label: `${ordinal(k + 1)} winner of the batch`,
    published: published[k] ?? 'none',
    rerun: replayed.winners[k] ?? 'none',
    note: `Same entry list and random number (quicknet #${formatBeacon(replayed.commitment.beaconRound)}), different result, so the published winners don’t follow from the draw.`,
  }
}

function ordinal(n: number): string {
  const tens = n % 100
  const suffix = tens >= 11 && tens <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ?? 'th'
  return `${n}${suffix}`
}

const shortHex = (hex: string) => (hex.length > 12 ? `${hex.slice(0, 8)}…${hex.slice(-4)}` : hex)

const batchName = (batch: Batch) => `Round ${batch.round} · Batch ${batch.batch}`
const list = (ids: readonly string[]) => (ids.length === 0 ? 'none' : ids.join(', '))
const words = (status: string) => ({ COMMITTED: 'locked in', REVEALED: 'drawn', VOIDED: 'voided' })[status] ?? status

const yieldToScreen = () => new Promise((resolve) => setTimeout(resolve, 0))
