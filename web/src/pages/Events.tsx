import { Link } from 'react-router'

import { type EventSummary, listEvents } from '../api'
import { PlusIcon } from '../components/icons'
import { Badge } from '../components/ui/Badge'
import { buttonClass } from '../components/ui/buttonClass'
import { formatShortDay } from '../lib/dates'
import { useLoaded } from '../lib/useLoaded'
import { consolePath, eventPath } from '../paths'
import { PlanBadge } from '../setup/PlanBadge'
import './Events.css'

const ROLE_LABEL = { owner: 'Owner', operator: 'Operator' } as const

const counted = (n: number, one: string, many: string) => `${n.toLocaleString('en-US')} ${n === 1 ? one : many}`

/** "Sat 17 Apr 2027 · 412 entries · 3 rounds", leaving out what isn't set up yet. */
function about(event: EventSummary): string {
  return [
    event.date && formatShortDay(event.date),
    event.entry_count > 0 && counted(event.entry_count, 'entry', 'entries'),
    event.round_count > 0 && counted(event.round_count, 'round', 'rounds'),
  ]
    .filter(Boolean)
    .join(' · ')
}

/** Screen 2.3, the signed-in start page: the events this account owns or helps run. */
export function Events() {
  const { value: events, failed } = useLoaded(listEvents)

  return (
    <main className="page">
      <div className="events__header">
        <div className="events__title">
          <h1 className="heading-1">Your events</h1>
          <p className="muted">
            Events you own or help run. Owners set up and void; operators run the draw.
          </p>
        </div>
        <Link to="/events/new" className={buttonClass()}>
          <PlusIcon />
          New event
        </Link>
      </div>
      {failed ? (
        <p role="alert" className="alert">
          Your events didn’t load. Reload the page to try again.
        </p>
      ) : events === null ? (
        <p className="muted" aria-busy="true">
          Loading your events…
        </p>
      ) : events.length === 0 ? (
        <div className="events__empty">
          <h2 className="heading-3">No events yet</h2>
          <p className="muted">Create one to load your entry list and plan the rounds.</p>
        </div>
      ) : (
        <ul className="events__list">
          {events.map((event) => (
            <EventCard key={event.id} event={event} />
          ))}
        </ul>
      )}
    </main>
  )
}

function EventCard({ event }: { event: EventSummary }) {
  const locked = event.frozen_at !== null
  const settingUp = !locked && event.role === 'owner'
  return (
    <li className="event-card">
      <div className="event-card__title">
        <div className="event-card__name">
          <h2 className="heading-3">{event.name}</h2>
          <PlanBadge event={event} />
        </div>
        {about(event) && <p className="small muted">{about(event)}</p>}
      </div>
      <div className="event-card__status">
        <span className="small muted">{ROLE_LABEL[event.role]}</span>
        {locked ? (
          <Badge kind="locked" size="small" />
        ) : (
          <Badge kind="neutral" size="small">
            Setting up
          </Badge>
        )}
        <Link
          to={locked ? consolePath(event.id) : eventPath(event.id)}
          className={buttonClass(locked ? 'primary' : 'secondary', 'small')}
        >
          {locked ? 'Open console' : settingUp ? 'Continue setup' : 'View'}
        </Link>
      </div>
    </li>
  )
}
