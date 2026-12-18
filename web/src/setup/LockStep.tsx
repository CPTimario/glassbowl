import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'

import { ApiError, freezeEntries, listRounds, type Round } from '../api'
import { DownloadIcon, LockIcon, VerifiedIcon } from '../components/icons'
import { Checkbox } from '../components/ui/controls'
import { useListSummary } from '../events/listSummary'
import { formatShortDay } from '../lib/dates'
import { messageOf } from '../lib/errorMessages'
import { eventPath } from '../paths'

import { useSetup } from './context'
import { idRange } from './ids'
import { planSummary } from './plan'
import { setupPath } from './steps'
import { StepPage } from './StepPage'
import { CheckoutNote, type Limit, UpgradeCallout } from './UpgradeCallout'
import { paying, useCheckoutReturn } from './useCheckoutReturn'

/** The plan limit a refused lock ran into, if the wizard can offer a way past it. Limits checked
 * earlier can still be hit here, for instance after a refund put the event back on Free. */
function limitOf(error: unknown, total: number): Limit | null {
  if (!(error instanceof ApiError) || error.code !== 'plan_limit_exceeded') return null
  const { limit } = (error.details ?? {}) as { limit?: string }
  if (limit === 'entries') return { kind: 'entries', total }
  if (limit === 'rounds' || limit === 'free_events') return { kind: limit }
  return null
}

/** Screen 3.6: a last look, then lock the list in for good. */
export function LockStep() {
  const { event, setEvent } = useSetup()
  const navigate = useNavigate()
  const checkout = useCheckoutReturn(event, setEvent)
  const [limit, setLimit] = useState<Limit | null>(null)
  const { summary, failed } = useListSummary(event.id)
  const [rounds, setRounds] = useState<Round[] | null>(null)
  const [checked, setChecked] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let current = true
    listRounds(event.id)
      .then((found) => current && setRounds(found))
      .catch((error: unknown) => current && setFailure(messageOf(error)))
    return () => {
      current = false
    }
  }, [event.id])

  const lock = async () => {
    setBusy(true)
    setFailure(null)
    setLimit(null)
    try {
      await freezeEntries(event.id)
      navigate(eventPath(event.id), { replace: true })
    } catch (error) {
      const reached = limitOf(error, summary?.total ?? 0)
      if (reached) setLimit(reached)
      else setFailure(messageOf(error))
      setBusy(false)
    }
  }

  const missing =
    summary?.total === 0 ? 'Add your entries first.' : rounds?.length === 0 ? 'Add at least one round first.' : null
  const ready = summary !== null && rounds !== null && !missing

  return (
    <StepPage
      step="lock"
      eventId={event.id}
      title="Lock in the list"
      intro="Before the first draw, the list is locked in. After that nobody, including you and us, can add, remove or reorder an entry."
      error={failed ? 'The list didn’t load. Reload the page to try again.' : (missing ?? failure)}
      busy={busy}
      continueLabel="Lock in the list"
      continueIcon={<LockIcon />}
      continueDisabled={!ready || !checked}
      back={setupPath(event.id, 'rounds')}
      onContinue={() => void lock()}
    >
      <CheckoutNote status={checkout} />
      {limit && !paying(checkout) && <UpgradeCallout event={event} limit={limit} step="lock" />}
      <dl className="summary">
        <div className="summary__row">
          <dt>Event</dt>
          <dd>{event.date ? `${event.name} · ${formatShortDay(event.date)}` : event.name}</dd>
        </div>
        <div className="summary__row">
          <dt>Entries</dt>
          <dd>
            {summary
              ? [
                  summary.total,
                  summary.first && summary.last && `IDs ${idRange(summary.first, summary.last)}`,
                  'no duplicates',
                ]
                  .filter(Boolean)
                  .join(' · ')
              : '…'}
          </dd>
        </div>
        <div className="summary__row">
          <dt>Rounds</dt>
          <dd>
            {rounds === null
              ? '…'
              : rounds.length === 0
                ? 'None yet'
                : rounds.map((round) => (
                    <span key={round.number} className="summary__line">
                      {round.prize} · {round.winners} {round.winners === 1 ? 'winner' : 'winners'}
                    </span>
                  ))}
          </dd>
        </div>
        <div className="summary__row">
          <dt>Plan</dt>
          <dd>{planSummary(event)}</dd>
        </div>
      </dl>
      <div className="lock-points">
        <p className="label muted">When you lock in</p>
        <ul>
          <li>
            <LockIcon />
            The IDs and their order are fixed for every round.
          </li>
          <li>
            <VerifiedIcon />
            The list’s fingerprint goes into the public record, so anyone can check it later.
          </li>
          <li>
            <DownloadIcon size={16} />
            You can still download the ID list and send people their numbers.
          </li>
        </ul>
      </div>
      <Checkbox checked={checked} onChange={(change) => setChecked(change.target.checked)}>
        I’ve checked the list. Lock it in.
      </Checkbox>
    </StepPage>
  )
}
