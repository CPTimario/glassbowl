import { roundTime } from '../public/drand'
import type { PublicBatchStatus, PublicIndex, PublicReplacement, PublicResult, PublicRound } from '../public/publicApi'

/** The public record of an event's draws, as the audit page lists it: every commitment, voided
 * ones included, round by round, worked out from the public index and its results. */

export type Row = {
  /** Its place in the public index: the order commitments were made, the bundle's order too. */
  index: number
  round: number
  batch: number
  status: PublicBatchStatus
  /** The commitment's hash: what was locked in before the random number existed. */
  commitmentHash: string
  /** The drand round it was locked in to. */
  beaconRound: number
  /** Whether the batch was revealed with that random number. */
  revealed: boolean
  winners: string[]
  replacements: PublicReplacement[]
  voidReason: string | null
  /** A void batch that was locked in again under the same number. */
  lockedInAgain: boolean
}

export type RoundRecord = {
  round: PublicRound
  rows: Row[]
  /** Winners that count: those of batches revealed and not voided. */
  drawn: number
  state: 'complete' | 'drawing' | 'waiting'
}

export type Stats = { batches: number; winners: number; redraws: number; voids: number }

export type EventRecord = { rounds: RoundRecord[]; stats: Stats }

export function recordOf(index: PublicIndex, results: Record<string, PublicResult>): EventRecord {
  const rows: Row[] = []
  for (const [i, entry] of index.batches.entries()) {
    const result = results[entry.result]
    if (!result) continue
    rows.push({
      index: i,
      round: result.round,
      batch: result.batch,
      status: result.status,
      commitmentHash: result.commitmentHash,
      beaconRound: result.commitment.beaconRound,
      revealed: result.beacon !== null,
      winners: result.winners,
      replacements: result.replacements,
      voidReason: result.voidReason,
      lockedInAgain: false,
    })
  }
  rows.forEach((row, i) => {
    if (row.status === 'VOIDED') {
      row.lockedInAgain = rows.slice(i + 1).some((later) => later.round === row.round && later.batch === row.batch)
    }
  })

  const rounds = index.rounds.map((round): RoundRecord => {
    const mine = rows.filter((row) => row.round === round.round)
    const drawn = mine.filter((row) => row.status === 'REVEALED').reduce((sum, row) => sum + row.winners.length, 0)
    const state = drawn >= round.winners ? 'complete' : mine.length > 0 ? 'drawing' : 'waiting'
    return { round, rows: mine, drawn, state }
  })

  const stats: Stats = {
    batches: rows.filter((row) => row.revealed).length,
    winners: rows.filter((row) => row.status === 'REVEALED').reduce((sum, row) => sum + row.winners.length, 0),
    redraws: rows.reduce((sum, row) => sum + row.replacements.length, 0),
    voids: rows.filter((row) => row.status === 'VOIDED').length,
  }
  return { rounds, stats }
}

/** The entries ``id`` stands in for, earliest first: a redraw of a redraw is a chain. */
export function replacedBefore(row: Row, id: string): string[] {
  const before = new Map(row.replacements.map((r) => [r.replacedBy, r.entryId]))
  const chain: string[] = []
  for (let earlier = before.get(id); earlier !== undefined && !chain.includes(earlier); earlier = before.get(earlier)) {
    chain.unshift(earlier)
  }
  return chain
}

/** "5 winners · 1 batch · all entries could win · drawing now". */
export function roundSummary(record: RoundRecord, first: boolean): string {
  const { round, state } = record
  const batches = Math.ceil(round.winners / round.batchSize)
  const parts = [
    round.winners === 1 ? '1 winner' : `${round.winners} winners`,
    batches === 1 ? '1 batch' : `${round.batchSize} per batch`,
    first ? 'all entries could win' : round.priorWinners === 'EXCLUDE' ? 'earlier winners left out' : 'earlier winners could win again',
  ]
  if (!round.liveView && state !== 'complete') parts.push('winners published when the round ends')
  if (state === 'drawing') parts.push('in progress')
  return parts.join(' · ')
}

/** Why a batch was voided, in plain words. The server's own reasons have names; anything else is
 * what the event's owner wrote. */
export function voidWords(reason: string | null): { text: string; by: 'glassbowl' | 'owner' } {
  if (reason === 'BeaconUnavailable') return { text: 'the random number didn’t arrive in time', by: 'glassbowl' }
  if (reason === 'BeaconSignatureInvalid') return { text: 'the random number failed its signature check', by: 'glassbowl' }
  return { text: reason ?? 'no reason given', by: 'owner' }
}

/** A batch locked in but not shown yet: still waiting for its random number, or (live view off)
 * drawn and held until the round ends. */
export function waitingWords(row: Row, round: PublicRound, now: number): string {
  const due = roundTime(row.beaconRound)
  if (now < due) return `Drawing in ${Math.ceil((due - now) / 1000)} s`
  return round.liveView ? 'Drawing…' : 'Drawn · shown when the round ends'
}

/** How long after its beacon round a locked-in batch is still expected to be revealed any moment. */
const REVEAL_GRACE_MS = 30_000

/** Whether a locked-in batch is about to be revealed, so the page should ask often. Not one held
 * until its round ends (live view off), nor one locked in and then left: those can wait hours. */
export const isDue = (row: Row, now: number) =>
  row.status === 'COMMITTED' && now < roundTime(row.beaconRound) + REVEAL_GRACE_MS

/** ``8413555`` as "8 413 555", as the boards write drand rounds. */
export const formatBeacon = (round: number) => round.toLocaleString('en-US').replaceAll(',', ' ')

/** The list fingerprint grouped for reading aloud: "9f3c 61d0 a2e8 … 7b14". */
export function groupedHash(hex: string): string {
  const head = hex.slice(0, 12).match(/.{4}/g) ?? []
  return `${head.join(' ')} … ${hex.slice(-4)}`
}
