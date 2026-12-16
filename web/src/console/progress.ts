import type { Batch, RoundState } from '../api'

/** How many batches a round takes when every batch is full. */
export const batchesIn = (round: { winners: number; batch_size: number }) =>
  Math.ceil(round.winners / round.batch_size)

export const isComplete = (round: RoundState) => round.drawn >= round.winners

/** The round's batches that count: not voided. */
export const counting = (round: RoundState) => round.batches.filter((batch) => batch.status !== 'VOIDED')

/** The round's newest batch, voided or not. */
export const latestBatch = (round: RoundState): Batch | undefined => round.batches.at(-1)

/** The first round still to finish: the one drawing happens in. Rounds are drawn in order. */
export function currentRound(rounds: RoundState[]): RoundState | undefined {
  return rounds.find((round) => !isComplete(round))
}

export type RoundProgress =
  | { kind: 'complete'; winners: number }
  | { kind: 'drawing' | 'drawn'; batch: number; of: number }
  | { kind: 'ready'; of: number }
  | { kind: 'waiting' }

/** One line of the sidebar: where each round stands. */
export function progressOf(round: RoundState, current: RoundState | undefined): RoundProgress {
  if (isComplete(round)) return { kind: 'complete', winners: round.winners }
  const of = batchesIn(round)
  const latest = counting(round).at(-1)
  if (latest) return { kind: latest.status === 'COMMITTED' ? 'drawing' : 'drawn', batch: latest.batch, of }
  return round.number === current?.number ? { kind: 'ready', of } : { kind: 'waiting' }
}

/** "first", "second"…, for "This would be the second void in this event." */
export function ordinal(n: number): string {
  const words = ['first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth']
  return words[n - 1] ?? `${n}th`
}

/** A drand round number with thousands separators, as the design shows it: "12,483,281". */
export const formatRound = (beaconRound: number) => beaconRound.toLocaleString('en-US')
