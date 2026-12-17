import { useNavigate } from 'react-router'

import { entriesExportUrl } from '../api'
import { DownloadIcon, VerifiedIcon, WarningIcon } from '../components/icons'
import { buttonClass } from '../components/ui/buttonClass'
import { StatCard } from '../components/ui/controls'
import { EntryTable } from '../events/EntryTable'
import { useListSummary } from '../events/listSummary'

import { useSetup } from './context'
import { IdRange } from './IdRange'
import { overPlan, passCovers, planName } from './plan'
import { setupPath } from './steps'
import { StepPage } from './StepPage'
import { UpgradeCallout } from './UpgradeCallout'
import { useCheckoutReturn } from './useCheckoutReturn'

const NOTES = {
  waiting: 'Payment received, updating your event…',
  done: 'Event Pass added. Thank you!',
  slow: 'Your payment is taking longer than usual to reach us. Reload the page in a minute; if the pass still isn’t there, email hello@glassbowl.app.',
  cancelled: 'Payment cancelled. Nothing was charged.',
} as const

/** Screen 3.4: the list the draw will use, with the ID-to-row download. */
export function CheckStep() {
  const { event, setEvent, upload, autoIds } = useSetup()
  const navigate = useNavigate()
  const { summary, failed } = useListSummary(event.id)
  const checkout = useCheckoutReturn(event, setEvent)
  const empty = summary?.total === 0
  const over = summary !== null && overPlan(event, summary.total)
  const paying = checkout === 'waiting' || checkout === 'slow' // no second "Buy" meanwhile
  const limit = event.limits.entries.toLocaleString('en-US')

  return (
    <StepPage
      step="check"
      eventId={event.id}
      title="Check the IDs"
      intro="This is the list the draw will use. Download it to tell people their numbers before the event."
      error={
        failed ? 'The list didn’t load. Reload the page to try again.' : empty ? 'Add your entries first.' : null
      }
      continueDisabled={!summary || empty || over}
      back={setupPath(event.id, upload ? 'columns' : 'entries')}
      footnote={
        over &&
        (paying
          ? 'Your payment is on its way to us.'
          : passCovers(event, summary.total)
          ? 'Buy an Event Pass or use a smaller list to continue.'
          : 'Contact us or use a smaller list to continue.')
      }
      onContinue={() => navigate(setupPath(event.id, 'rounds'))}
    >
      {checkout !== 'none' && (
        <p role="status" className={checkout === 'slow' ? 'alert' : 'callout'} aria-busy={checkout === 'waiting'}>
          {NOTES[checkout]}
        </p>
      )}
      {over && !paying && <UpgradeCallout event={event} total={summary.total} />}
      <div className="setup__stats">
        <StatCard
          label="Entries"
          value={summary?.total.toLocaleString('en-US') ?? '…'}
          tone={over ? 'warning' : undefined}
          icon={over ? <WarningIcon /> : undefined}
          note={
            over
              ? `Over the ${planName(event)} limit of ${limit}`
              : summary && `${planName(event)} plan: up to ${limit}`
          }
        />
        <StatCard
          label="IDs"
          value={summary?.first && summary.last ? <IdRange first={summary.first} last={summary.last} /> : '…'}
          note={autoIds === null ? undefined : autoIds ? 'In file order' : 'From your file'}
        />
        <StatCard
          label="Duplicates"
          value="None"
          tone="verified"
          icon={<VerifiedIcon />}
          note="Every ID is unique"
        />
      </div>
      <EntryTable
        eventId={event.id}
        actions={
          <>
            <a href={entriesExportUrl(event.id)} download className={buttonClass('secondary')}>
              <DownloadIcon />
              Download the ID list
            </a>
            <p className="small muted">A CSV with each ID and its row in your file.</p>
          </>
        }
      />
    </StepPage>
  )
}
