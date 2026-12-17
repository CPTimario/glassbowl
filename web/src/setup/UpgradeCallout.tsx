import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import { type CheckoutStep, type EventSummary, startCheckout } from '../api'
import { TicketIcon, UploadIcon } from '../components/icons'
import { buttonClass } from '../components/ui/buttonClass'
import { messageOf } from '../lib/errorMessages'

import { CONTACT, CONTACT_REPLY, customPlanMailto, EVENT_PASS_ENTRIES, EVENT_PASS_PRICE, passCovers, planName } from './plan'
import { setupPath } from './steps'
import type { CheckoutReturn } from './useCheckoutReturn'

const count = (n: number) => n.toLocaleString('en-US')

/** The limit the organiser has reached: the list's size, the rounds, the logo, or (at the lock)
 * Free's one live event at a time. */
export type Limit = { kind: 'entries'; total: number } | { kind: 'rounds' } | { kind: 'logo' } | { kind: 'free_events' }

const EITHER_WAY = 'Checking the draw stays free for everyone either way.'

function title(event: EventSummary, limit: Limit): string {
  switch (limit.kind) {
    case 'entries':
      return `This list has ${count(limit.total)} entries. ${planName(event)} covers up to ${count(event.limits.entries)}.`
    case 'rounds':
      return `${planName(event)} covers up to ${event.limits.rounds ?? 0} rounds.`
    case 'logo':
      return `On ${planName(event)}, the projector shows “Powered by Glassbowl”.`
    case 'free_events':
      return `${planName(event)} allows one live event at a time, and another of yours hasn’t finished yet.`
  }
}

function offer(limit: Limit): string {
  switch (limit.kind) {
    case 'entries':
      return `An Event Pass covers this event up to ${count(EVENT_PASS_ENTRIES)} entries for ${EVENT_PASS_PRICE}, paid once.`
    case 'rounds':
      return `An Event Pass gives this event unlimited rounds, helpers to run the draw and your logo on the projector, for ${EVENT_PASS_PRICE} paid once.`
    case 'logo':
      return `An Event Pass puts your logo there instead, with unlimited rounds and helpers to run the draw, for ${EVENT_PASS_PRICE} paid once.`
    case 'free_events':
      return `An Event Pass lets this event go live alongside it, with unlimited rounds and your logo on the projector, for ${EVENT_PASS_PRICE} paid once.`
  }
}

/** Screen 3.7 and its kin: the event has reached a limit of its plan. Offers the Event Pass when
 * it would lift it (paid on Stripe's page, which sends the organiser back to ``step``), and
 * contact otherwise. */
export function UpgradeCallout({ event, limit, step }: { event: EventSummary; limit: Limit; step: CheckoutStep }) {
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const buyable = limit.kind === 'entries' ? passCovers(event, limit.total) : event.plan === 'FREE'

  useEffect(() => {
    // Back from Stripe's page, a browser may restore this page as it was left: busy.
    const restored = (change: PageTransitionEvent) => change.persisted && setBusy(false)
    window.addEventListener('pageshow', restored)
    return () => window.removeEventListener('pageshow', restored)
  }, [])

  const buy = async () => {
    setBusy(true)
    setFailure(null)
    try {
      const { url } = await startCheckout(event.id, step)
      window.location.assign(url)
    } catch (error) {
      setFailure(messageOf(error))
      setBusy(false)
    }
  }

  return (
    <div className="upgrade" role="region" aria-labelledby={`upgrade-${limit.kind}`}>
      <TicketIcon size={20} />
      <div className="upgrade__body">
        <p id={`upgrade-${limit.kind}`} className="upgrade__title">
          {title(event, limit)}
        </p>
        {buyable ? (
          <p>
            {offer(limit)} {EITHER_WAY} <Link to="/pricing">Compare plans</Link>
          </p>
        ) : (
          <p>
            For a list this size, email us at <a href={customPlanMailto(event)}>{CONTACT}</a>. We reply with a quote{' '}
            {CONTACT_REPLY}, and set the event up once it’s paid. {EITHER_WAY}
          </p>
        )}
        {failure && (
          <p role="alert" className="alert">
            {failure}
          </p>
        )}
        <div className="upgrade__actions">
          {buyable ? (
            <button type="button" className={buttonClass()} disabled={busy} onClick={() => void buy()}>
              <TicketIcon />
              {busy ? 'Opening the payment page…' : `Buy Event Pass · ${EVENT_PASS_PRICE}`}
            </button>
          ) : (
            <a href={customPlanMailto(event)} className={buttonClass()}>
              Contact us
            </a>
          )}
          {limit.kind === 'entries' && (
            <Link to={setupPath(event.id, 'entries')} className={buttonClass('ghost')}>
              <UploadIcon size={16} />
              Use a different file
            </Link>
          )}
        </div>
      </div>
    </div>
  )
}

const NOTES = {
  waiting: 'Payment received, updating your event…',
  done: 'Event Pass added. Thank you!',
  slow: 'Your payment is taking longer than usual to reach us. Reload the page in a minute; if the pass still isn’t there, email hello@glassbowl.app.',
  cancelled: 'Payment cancelled. Nothing was charged.',
} as const

/** Where a payment stands after Stripe sent the organiser back, if it sent them back here. */
export function CheckoutNote({ status }: { status: CheckoutReturn }) {
  if (status === 'none') return null
  return (
    <p role="status" className={status === 'slow' ? 'alert' : 'callout'} aria-busy={status === 'waiting'}>
      {NOTES[status]}
    </p>
  )
}
