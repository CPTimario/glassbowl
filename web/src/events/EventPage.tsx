import { useCallback } from 'react'
import { Link, Navigate, useParams, useSearchParams } from 'react-router'

import { entriesExportUrl, type EventSummary, getEvent, listEntries, listRounds, type Round } from '../api'
import { DownloadIcon } from '../components/icons'
import { EventLoadFailed, PageLoading } from '../components/PageStatus'
import { Badge } from '../components/ui/Badge'
import { buttonClass } from '../components/ui/buttonClass'
import { FingerprintChip } from '../components/ui/FingerprintChip'
import { useCrumb } from '../layouts/crumb'
import { formatShortDay } from '../lib/dates'
import { useLoaded } from '../lib/useLoaded'
import { consolePath } from '../paths'
import { PlanBadge } from '../setup/PlanBadge'
import { roundSummary } from '../setup/rounds'
import { setupPath } from '../setup/steps'

import { EntryTable } from './EntryTable'
import { PeopleSection } from './PeopleSection'
import '../setup/setup.css'
import './EventPage.css'

type Loaded = { event: EventSummary; rounds: Round[]; entries: number }

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'entries', label: 'Entries' },
  { id: 'rounds', label: 'Rounds' },
  { id: 'people', label: 'People' },
] as const
type Tab = (typeof TABS)[number]['id']

/** The tab ``?tab=`` names, or Overview. */
function tabOf(param: string | null): Tab {
  return TABS.find((tab) => tab.id === param)?.id ?? 'overview'
}

/** Whether the event has a People tab: only on a plan with operators. */
const hasPeople = (event: EventSummary) => event.limits.max_operators > 0

/** An event's page. While the owner is still setting it up, it sends them back into setup; once
 * the list is locked in (or for an operator), it shows the list and the rounds, read-only. */
export function EventPage() {
  const { eventId = '' } = useParams()
  const [params] = useSearchParams()
  const load = useCallback(async (): Promise<Loaded> => {
    const [event, rounds, page] = await Promise.all([
      getEvent(eventId),
      listRounds(eventId),
      listEntries(eventId, { limit: 1 }),
    ])
    return { event, rounds, entries: page.total }
  }, [eventId])
  const { value: loaded, failed, error } = useLoaded(load)
  useCrumb(loaded?.event.name)

  if (failed) return <EventLoadFailed error={error} />
  if (!loaded) return <PageLoading>Loading the event…</PageLoading>

  const { event, rounds, entries } = loaded
  const owner = event.role === 'owner'
  const frozen = event.frozen_at !== null
  const tabs = TABS.filter((tab) => tab.id !== 'people' || hasPeople(event))
  const asked = tabOf(params.get('tab'))
  const tab = tabs.some((t) => t.id === asked) ? asked : 'overview'
  // During setup the owner works in the setup steps; People is the one tab they can open here.
  if (owner && !frozen && tab !== 'people') {
    const step = entries === 0 ? 'entries' : rounds.length === 0 ? 'rounds' : 'lock'
    return <Navigate to={setupPath(event.id, step)} replace />
  }

  const about = [event.date && formatShortDay(event.date), event.organiser && `Run by ${event.organiser}`].filter(Boolean)
  return (
    <main className="page event-page">
      <div className="event-page__heading">
        <div className="event-page__title">
          <h1 className="heading-1">{event.name}</h1>
          <PlanBadge event={event} />
        </div>
        {about.length > 0 && <p className="muted">{about.join(' · ')}</p>}
      </div>

      <nav className="event-tabs" aria-label="Event">
        {tabs.map(({ id, label }) => (
          <Link
            key={id}
            to={{ search: id === 'overview' ? '' : `?tab=${id}` }}
            replace
            className="event-tabs__tab"
            aria-current={tab === id ? 'page' : undefined}
          >
            {label}
          </Link>
        ))}
      </nav>

      {tab === 'overview' && <Overview event={event} />}
      {tab === 'entries' && (
        <section className="event-page__section" aria-labelledby="entries-heading">
          <h2 id="entries-heading" className="heading-3">
            Entries
          </h2>
          <EntryTable
            eventId={event.id}
            actions={
              owner && (
                <a href={entriesExportUrl(event.id)} download className={buttonClass('secondary')}>
                  <DownloadIcon />
                  Download the ID list
                </a>
              )
            }
          />
          <p className="muted">{retentionNote(event)}</p>
        </section>
      )}
      {tab === 'rounds' && <Rounds rounds={rounds} />}
      {tab === 'people' && <PeopleSection key={event.id} event={event} />}
    </main>
  )
}

/** Where the event stands, and the way to its console. */
function Overview({ event }: { event: EventSummary }) {
  const frozen = event.frozen_at !== null
  return (
    <section className="event-page__section" aria-label="Overview">
      <div className="event-page__status">
        {frozen ? (
          <Badge kind="locked" />
        ) : (
          <Badge kind="neutral" size="small">
            Setting up
          </Badge>
        )}
        {event.pool_root && <FingerprintChip value={event.pool_root} label="list fingerprint" />}
      </div>
      {frozen ? (
        <div>
          <Link to={consolePath(event.id)} className={buttonClass()}>
            Open console
          </Link>
        </div>
      ) : (
        <p className="callout">The owner is still setting this event up, so the list can still change.</p>
      )}
    </section>
  )
}

function Rounds({ rounds }: { rounds: Round[] }) {
  return (
    <section className="event-page__section" aria-labelledby="rounds-heading">
      <h2 id="rounds-heading" className="heading-3">
        Rounds
      </h2>
      {rounds.length === 0 ? (
        <p className="muted">No rounds yet.</p>
      ) : (
        <div className="rounds">
          {rounds.map((round) => (
            <div key={round.number} className="round-card">
              <div className="round-card__text">
                <h3 className="round-card__title">
                  Round {round.number} · {round.prize}
                </h3>
                <p className="small muted">{roundSummary(round)}</p>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

/** What happens to the list's private columns, or what happened to them. */
function retentionNote(event: EventSummary): string {
  const day = (iso: string) =>
    new Intl.DateTimeFormat('en-GB', { dateStyle: 'long', timeZone: event.time_zone ?? 'UTC' }).format(new Date(iso))
  if (event.private_deleted_at) {
    return `Names and other private columns were deleted on ${day(event.private_deleted_at)}. Entries show their IDs.`
  }
  if (!event.private_deletion_due) return 'Names and other private columns are kept until the event has a date.'
  return `Names and other private columns are deleted on ${day(event.private_deletion_due)}, ${
    event.retention_days === 1 ? '1 day' : `${event.retention_days} days`
  } after the event. IDs, fingerprints and the record stay.`
}
