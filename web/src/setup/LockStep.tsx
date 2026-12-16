import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'

import { freezeEntries, listRounds, type Round } from '../api'
import { DownloadIcon, LockIcon, VerifiedIcon } from '../components/icons'
import { Checkbox } from '../components/ui/controls'
import { formatDay } from '../dates'
import { useListSummary } from '../events/listSummary'

import { useSetup } from './context'
import { idRange } from './ids'
import { messageOf } from './messages'
import { setupPath } from './steps'
import { StepPage } from './StepPage'

const FREE_ENTRIES = 100

/** Screen 3.6: a last look, then lock the list in for good. */
export function LockStep() {
  const { event } = useSetup()
  const navigate = useNavigate()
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
    try {
      await freezeEntries(event.id)
      navigate(`/events/${encodeURIComponent(event.id)}`, { replace: true })
    } catch (error) {
      setFailure(messageOf(error))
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
      <dl className="summary">
        <div className="summary__row">
          <dt>Event</dt>
          <dd>{event.date ? `${event.name} · ${formatDay(event.date)}` : event.name}</dd>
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
        {summary && summary.total <= FREE_ENTRIES && (
          <div className="summary__row">
            <dt>Plan</dt>
            <dd>Free · up to {FREE_ENTRIES} entries</dd>
          </div>
        )}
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
