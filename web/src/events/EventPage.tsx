import { useEffect, useState } from 'react'
import { Link, Navigate, useParams } from 'react-router'

import { entriesExportUrl, type EventSummary, getEvent, listEntries, listRounds, type Round } from '../api'
import { DownloadIcon } from '../components/icons'
import { Badge } from '../components/ui/Badge'
import { buttonClass } from '../components/ui/buttonClass'
import { FingerprintChip } from '../components/ui/FingerprintChip'
import { useCrumb } from '../layouts/crumb'
import { formatDay } from '../lib/dates'
import { messageOf } from '../lib/errorMessages'
import { roundSummary } from '../setup/rounds'
import { setupPath } from '../setup/steps'

import { EntryTable } from './EntryTable'
import '../setup/setup.css'
import './EventPage.css'

type Loaded = { event: EventSummary; rounds: Round[]; entries: number }

/** An event's page. While the owner is still setting it up, it sends them back into setup; once
 * the list is locked in (or for an operator), it shows the list and the rounds, read-only. */
export function EventPage() {
  const { eventId = '' } = useParams()
  const [loaded, setLoaded] = useState<Loaded | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  useCrumb(loaded?.event.name)

  useEffect(() => {
    let current = true
    Promise.all([getEvent(eventId), listRounds(eventId), listEntries(eventId, { limit: 1 })])
      .then(([event, rounds, page]) => current && setLoaded({ event, rounds, entries: page.total }))
      .catch((error: unknown) => current && setFailure(messageOf(error)))
    return () => {
      current = false
    }
  }, [eventId])

  if (failure) {
    return (
      <main className="page">
        <p role="alert" className="alert">
          This event didn’t load. {failure}
        </p>
      </main>
    )
  }
  if (!loaded) {
    return (
      <main className="page" aria-busy="true">
        <p className="muted">Loading the event…</p>
      </main>
    )
  }

  const { event, rounds, entries } = loaded
  const owner = event.role === 'owner'
  const frozen = event.frozen_at !== null
  if (owner && !frozen) {
    const step = entries === 0 ? 'entries' : rounds.length === 0 ? 'rounds' : 'lock'
    return <Navigate to={setupPath(event.id, step)} replace />
  }

  const about = [event.date && formatDay(event.date), event.organiser && `Run by ${event.organiser}`].filter(Boolean)
  return (
    <main className="page event-page">
      <div className="event-page__heading">
        <h1 className="heading-1">{event.name}</h1>
        {about.length > 0 && <p className="muted">{about.join(' · ')}</p>}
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
        {frozen && (
          <div>
            <Link to={`/events/${encodeURIComponent(event.id)}/console`} className={buttonClass()}>
              Open console
            </Link>
          </div>
        )}
        {!frozen && (
          <p className="callout">The owner is still setting this event up, so the list can still change.</p>
        )}
      </div>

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
    </main>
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
