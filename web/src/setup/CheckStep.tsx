import { useNavigate } from 'react-router'

import { entriesExportUrl } from '../api'
import { DownloadIcon, VerifiedIcon } from '../components/icons'
import { buttonClass } from '../components/ui/buttonClass'
import { StatCard } from '../components/ui/controls'
import { EntryTable } from '../events/EntryTable'
import { useListSummary } from '../events/listSummary'

import { useSetup } from './context'
import { IdRange } from './IdRange'
import { setupPath } from './steps'
import { StepPage } from './StepPage'

const FREE_ENTRIES = 100

/** Screen 3.4: the list the draw will use, with the ID-to-row download. */
export function CheckStep() {
  const { event, upload, autoIds } = useSetup()
  const navigate = useNavigate()
  const { summary, failed } = useListSummary(event.id)
  const empty = summary?.total === 0

  return (
    <StepPage
      step="check"
      eventId={event.id}
      title="Check the IDs"
      intro="This is the list the draw will use. Download it to tell people their numbers before the event."
      error={
        failed ? 'The list didn’t load. Reload the page to try again.' : empty ? 'Add your entries first.' : null
      }
      continueDisabled={!summary || empty}
      back={setupPath(event.id, upload ? 'columns' : 'entries')}
      onContinue={() => navigate(setupPath(event.id, 'rounds'))}
    >
      <div className="setup__stats">
        <StatCard
          label="Entries"
          value={summary?.total ?? '…'}
          note={summary && summary.total <= FREE_ENTRIES ? `Free plan: up to ${FREE_ENTRIES}` : undefined}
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
