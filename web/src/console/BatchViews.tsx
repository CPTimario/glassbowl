import { type Batch, winnersExportUrl } from '../api'
import { LockIcon, ProjectorIcon, WinnerIcon } from '../components/icons'
import { Badge } from '../components/ui/Badge'
import { Button } from '../components/ui/Button'
import { buttonClass } from '../components/ui/buttonClass'
import { clock } from '../lib/time'
import type { PresenterStatus } from '../presenter/channel'
import { formatRound } from '../public/drand'

const timeOfDay = (at: number) =>
  new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' }).format(at)

/** Screen 4.2's countdown: the batch is locked in, its random number not out yet; ``again`` when
 * it was locked in afresh after a late random number (4.6). */
export function CountdownCard({ batch, lockedAt, now, again = false }: {
  batch: Batch
  lockedAt?: number
  now: number
  again?: boolean
}) {
  const left = (Date.parse(batch.reveal_at) - now) / 1000
  const locked = lockedAt ? `Locked in${again ? ' again' : ''} at ${timeOfDay(lockedAt)}. ` : ''
  const number = again ? 'The new random number' : 'The random number'
  return (
    <div className="batch-countdown">
      <div className="batch-countdown__text">
        <p className="batch-countdown__label">
          <LockIcon />
          Locked in{again ? ' again' : ''} · batch {batch.batch}
        </p>
        <p>
          {left > 0
            ? `${locked}${number} arrives in about ${Math.ceil(left)} ${Math.ceil(left) === 1 ? 'second' : 'seconds'}, and everyone sees the result at the same time.`
            : `${locked}${number} is due now; the result appears as soon as it arrives.`}
        </p>
      </div>
      <p className="batch-countdown__time" aria-hidden="true">
        {clock(left)}
      </p>
    </div>
  )
}

/** Screen 4.3's result: the batch's winners in the locked-in order. While the presenter window has
 * more to show (more screens of winners, or batches waiting their turn), Next there moves it on. */
export function ResultCard({ eventId, batch, presenter, onPresenterNext }: {
  eventId: string
  batch: Batch
  presenter: PresenterStatus | null
  onPresenterNext: () => void
}) {
  const more = presenter?.online === true && presenter.more
  return (
    <section className="batch-result" aria-labelledby={`batch-${batch.round}-${batch.batch}`}>
      <div className="batch-result__head">
        <h2 id={`batch-${batch.round}-${batch.batch}`} className="batch-result__title">
          Batch {batch.batch} · drawn
        </h2>
        <Badge kind="verified">Checked</Badge>
        <code className="batch-result__beacon">random number {formatRound(batch.beacon_round)}</code>
      </div>
      <ol className="batch-result__winners">
        {batch.winners.map((winner) => (
          <li key={winner.id}>
            <WinnerIcon />
            {/* Screen 4.3: the name the room hears first, its ID beside it in mono. */}
            <span className="batch-result__name">{winner.label || winner.id}</span>
            {winner.label && winner.label !== winner.id ? <span className="batch-result__id">{winner.id}</span> : <span />}
          </li>
        ))}
      </ol>
      <p>
        <WinnersDownload eventId={eventId} batch={batch} />
      </p>
      <p className="batch-result__presenter">
        <ProjectorIcon />
        {presenterNote(batch, presenter)}
        {more && (
          <Button variant="secondary" size="small" onClick={onPresenterNext}>
            Next on projector
          </Button>
        )}
      </p>
    </section>
  )
}

function presenterNote(batch: Batch, presenter: PresenterStatus | null): string {
  if (!presenter) return 'The presenter window isn’t open.'
  if (!presenter.online) return 'The presenter window has lost its connection.'
  const showing = presenter.showing
  if (!showing || showing.round !== batch.round || showing.batch !== batch.batch) {
    return 'The presenter window is open; this batch isn’t on screen yet.'
  }
  if (showing.shown >= showing.total) {
    return `On the projector: ${showing.total === 1 ? 'the winner' : `all ${showing.total} winners`} shown.`
  }
  return `On the projector: ${showing.shown} of ${showing.total} winners shown.`
}

/** Every batch of the round, with what became of it. */
export function BatchTable({ eventId, batches, now }: { eventId: string; batches: Batch[]; now: number }) {
  return (
    <section className="batches" aria-labelledby="batches-heading">
      <h2 id="batches-heading" className="label muted">
        Batches
      </h2>
      <div className="table">
        <table>
          <thead>
            <tr>
              <th scope="col">Batch</th>
              <th scope="col">Winners</th>
              <th scope="col">Status</th>
              <th scope="col">Random number</th>
              <th scope="col">Winners file</th>
            </tr>
          </thead>
          <tbody>
            {batches.map((batch) => (
              <tr key={batch.batch} className={batch.status === 'VOIDED' ? 'batches__void' : undefined}>
                <td>Batch {batch.batch}</td>
                <td className="table__text">{winnersText(batch)}</td>
                <td>
                  <BatchBadge batch={batch} />
                </td>
                <td>
                  {batch.status === 'COMMITTED' ? (
                    `arrives in ${clock((Date.parse(batch.reveal_at) - now) / 1000)}`
                  ) : batch.status === 'REVEALED' ? (
                    <code className="batches__beacon">{formatRound(batch.beacon_round)}</code>
                  ) : (
                    '–'
                  )}
                </td>
                <td>
                  <WinnersDownload eventId={eventId} batch={batch} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

/** The batch's winners as CSV (replacements in place of the winners they replaced). A batch that
 * isn't revealed, or was voided, has no winners to download. */
function WinnersDownload({ eventId, batch }: { eventId: string; batch: Batch }) {
  if (batch.status !== 'REVEALED') return '–'
  return (
    <a
      href={winnersExportUrl(eventId, batch.round, batch.batch)}
      download
      className={buttonClass('secondary', 'small')}
      aria-label={`Download winners (CSV), batch ${batch.batch}`}
    >
      Download winners (CSV)
    </a>
  )
}

/** "GB-0015 · GB-0128 · GB-0402 (for GB-0266)" */
function winnersText(batch: Batch): string {
  if (batch.status === 'COMMITTED' || batch.winners.length === 0) return '–'
  const replaced = new Map(batch.replacements.map((r) => [r.replaced_by.id, r.entry.id]))
  return batch.winners
    .map((winner) => (replaced.has(winner.id) ? `${winner.id} (for ${replaced.get(winner.id)})` : winner.id))
    .join(' · ')
}

function BatchBadge({ batch }: { batch: Batch }) {
  if (batch.status === 'VOIDED') return <Badge kind="void" size="small" />
  if (batch.status === 'COMMITTED') {
    return (
      <Badge kind="pending" size="small">
        Locked in
      </Badge>
    )
  }
  const redraws = batch.replacements.length
  if (redraws > 0) {
    return (
      <Badge kind="redraw" size="small">
        {redraws === 1 ? '1 redraw' : `${redraws} redraws`}
      </Badge>
    )
  }
  return (
    <Badge kind="verified" size="small">
      Checked
    </Badge>
  )
}
