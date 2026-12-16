import type { RoundFields } from '../api'

/** "10 winners · batches of 5 · 2 alternates per batch · whole batch on screen" */
export function roundSummary(round: RoundFields & { alternates: number | null }): string {
  const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`
  const parts = [
    plural(round.winners, 'winner', 'winners'),
    round.batch_size >= round.winners ? 'one batch' : `batches of ${round.batch_size}`,
    `${plural(round.alternates ?? round.batch_size, 'alternate', 'alternates')} per batch`,
    round.reveal_mode === 'one' ? 'one at a time on screen' : 'whole batch on screen',
  ]
  if (round.prior_winners === 'INCLUDE') parts.push('earlier winners can win again')
  return parts.join(' · ')
}
