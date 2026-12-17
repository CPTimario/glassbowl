import { useEffect, useMemo, useState } from 'react'
import { Navigate, Outlet, useParams } from 'react-router'

import { type EventSummary, getEvent } from '../api'
import { useCrumb } from '../layouts/crumb'
import { messageOf } from '../lib/errorMessages'

import { type Setup, SetupContext, type Upload } from './context'

/** The setup steps of one event. Holds what the steps share (the event, a file being mapped) and
 * sends anyone who can't set it up (an operator, or the list is locked in) to the event's page.
 * Keyed by event, so nothing held for one event (a chosen file) carries over to another. */
export function SetupLayout() {
  const { eventId = '' } = useParams()
  return <EventSetup key={eventId} eventId={eventId} />
}

function EventSetup({ eventId }: { eventId: string }) {
  const [event, setEvent] = useState<EventSummary | null>(null)
  const [failure, setFailure] = useState<string | null>(null)
  const [upload, setUpload] = useState<Upload | null>(null)
  const [autoIds, setAutoIds] = useState<boolean | null>(null)
  useCrumb(event?.name)

  useEffect(() => {
    let current = true
    getEvent(eventId)
      .then((found) => current && setEvent(found))
      .catch((error: unknown) => current && setFailure(messageOf(error)))
    return () => {
      current = false
    }
  }, [eventId])

  const setup = useMemo<Setup | null>(
    () => event && { event, setEvent, upload, setUpload, autoIds, setAutoIds },
    [event, upload, autoIds],
  )

  if (failure) {
    return (
      <main className="page">
        <p role="alert" className="alert">
          This event didn’t load. {failure}
        </p>
      </main>
    )
  }
  if (!setup) {
    return (
      <main className="page" aria-busy="true">
        <p className="muted">Loading the event…</p>
      </main>
    )
  }
  if (setup.event.frozen_at !== null || setup.event.role !== 'owner') {
    return <Navigate to={`/events/${encodeURIComponent(eventId)}`} replace />
  }
  return (
    <SetupContext value={setup}>
      <Outlet />
    </SetupContext>
  )
}
