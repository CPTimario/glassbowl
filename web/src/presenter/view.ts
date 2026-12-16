import type { RevealMode } from '../api'
import type { Winner } from '../components/ui/cards'
import { shortHash } from '../components/ui/shortHash'
import { formatRound } from '../console/progress'
import type { PresenterStatus } from './channel'
import { roundTime } from '../public/drand'
import type { PublicIndex, PublicResult, PublicRound } from '../public/publicApi'
import { type BatchKey, keyOf, type ShowState, screensOf, WINNERS_PER_SCREEN, winnersOn } from './show'

/** What one screen of the presenter window says, worked out from the public state. */
export type View =
  | { kind: 'loading' }
  | { kind: 'between'; eyebrow: string; headline: string }
  | { kind: 'countdown'; eyebrow: string; round: number; beaconRound: string; revealAt: number; held: boolean; fingerprint: string }
  | {
      kind: 'winners'
      eyebrow: string
      winners: Winner[]
      one: boolean
      replay: string
      page: { at: number; of: number } | null
      proof: string
    }
  | { kind: 'void'; eyebrow: string; batch: number; why: string | null }

export type ViewInput = {
  index: PublicIndex | null
  results: Record<string, PublicResult>
  show: ShowState
  modeOf: (round: number) => RevealMode
  labels: Record<string, string>
}

export type Shown = {
  view: View
  /** How many screens the batch on screen has: what Next steps through. */
  screens: number
  showing: PresenterStatus['showing']
  /** Whether Next does anything: on a batch of winners it always does (another screen, a batch
   * waiting, or "between draws" with the QR code); on a countdown or a void it doesn't. */
  more: boolean
}

const VOID_WHY: Record<string, string> = {
  BeaconUnavailable: 'The random number didn’t arrive in time.',
  BeaconSignatureInvalid: 'The random number didn’t check out.',
}

export function viewOf({ index, results, show, modeOf, labels }: ViewInput): Shown {
  const loading: Shown = { view: { kind: 'loading' }, screens: 1, showing: null, more: false }
  if (!index) return loading
  const latest = latestResults(index, results)
  if (!show.current) return { view: between(index.rounds, latest), screens: 1, showing: null, more: false }
  const result = latest.get(show.current)
  if (!result) return loading

  const round = index.rounds.find((r) => r.round === result.round)
  const roundLine = round?.prize ? `Round ${result.round} · ${round.prize}` : `Round ${result.round}`
  const of = round ? Math.ceil(round.winners / round.batchSize) : null
  const batchLine = of ? `Batch ${result.batch} of ${of}` : `Batch ${result.batch}`
  const fingerprint = shortHash(result.commitmentHash)

  if (result.status === 'COMMITTED') {
    const view: View = {
      kind: 'countdown',
      eyebrow: `${roundLine} · ${batchLine}`,
      round: result.round,
      beaconRound: formatRound(result.commitment.beaconRound),
      revealAt: roundTime(result.commitment.beaconRound),
      held: round?.liveView === false,
      fingerprint,
    }
    // Nothing to step through yet, so the console offers no Next.
    return { view, screens: 1, showing: null, more: false }
  }

  if (result.status === 'VOIDED') {
    const why = result.voidReason ? (VOID_WHY[result.voidReason] ?? null) : null
    return { view: { kind: 'void', eyebrow: `${roundLine} · ${batchLine}`, batch: result.batch, why }, screens: 1, showing: null, more: false }
  }

  const mode = modeOf(result.round)
  const total = result.winners.length
  const screens = screensOf(total, mode)
  const step = Math.min(show.step, screens - 1)
  const { from, to } = winnersOn(total, mode, step)
  let eyebrow: string
  if (mode === 'one') eyebrow = `${roundLine} · Batch ${result.batch} · Winner ${step + 1} of ${total}`
  else if (total > WINNERS_PER_SCREEN) eyebrow = `${roundLine} · Batch ${result.batch} · Winners ${from + 1}–${to} of ${total}`
  else eyebrow = `${roundLine} · ${batchLine} · ${total === 1 ? '1 winner' : `${total} winners`}`
  const redraw = result.replacements.at(-1)
  if (redraw) eyebrow += ` · ${redraw.replacedBy} replaces ${redraw.entryId}`
  const winners = result.winners.slice(from, to).map((id) => {
    const label = labels[id]
    return label && label !== id ? { id, label } : { id }
  })
  const beacon = result.beacon ? ` · random number ${formatRound(result.beacon.round)}` : ''
  const view: View = {
    kind: 'winners',
    eyebrow,
    winners,
    one: mode === 'one',
    replay: `${show.current}/${result.seq}/${mode}/${step}`,
    page: mode === 'batch' ? { at: step, of: screens } : null,
    proof: `Fingerprint ${fingerprint}${beacon}`,
  }
  const showing = { round: result.round, batch: result.batch, shown: mode === 'one' ? step + 1 : to, total }
  // Past the last screen and with nothing waiting, Next goes to "between draws" (the QR code).
  return { view, screens, showing, more: true }
}

/** Each batch's newest public result. A batch voided and locked in again keeps its number, so
 * the later commitment wins. */
function latestResults(index: PublicIndex, results: Record<string, PublicResult>): Map<BatchKey, PublicResult> {
  const latest = new Map<BatchKey, PublicResult>()
  for (const batch of index.batches) {
    const result = results[batch.result]
    if (result) latest.set(keyOf(batch), result)
    else latest.delete(keyOf(batch))
  }
  return latest
}

function between(rounds: PublicRound[], latest: Map<BatchKey, PublicResult>): View {
  const drawn = new Map<number, number>()
  for (const result of latest.values()) {
    if (result.status === 'REVEALED') drawn.set(result.round, (drawn.get(result.round) ?? 0) + result.winners.length)
  }
  const next = rounds.find((round) => (drawn.get(round.round) ?? 0) < round.winners)
  if (next) {
    const eyebrow = next.prize ? `Round ${next.round} · ${next.prize}` : `Round ${next.round}`
    return { kind: 'between', eyebrow, headline: 'Drawing soon' }
  }
  if (rounds.length === 0) return { kind: 'between', eyebrow: '', headline: 'Drawing soon' }
  const eyebrow = rounds.length === 1 ? 'The draw is complete' : `All ${rounds.length} rounds are drawn`
  return { kind: 'between', eyebrow, headline: 'That’s every winner.' }
}
