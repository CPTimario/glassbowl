import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import { type EventSummary, startCheckout } from '../api'
import { TicketIcon, UploadIcon } from '../components/icons'
import { buttonClass } from '../components/ui/buttonClass'

import { messageOf } from './messages'
import { CONTACT, EVENT_PASS_ENTRIES, EVENT_PASS_PRICE, passCovers, planName } from './plan'
import { setupPath } from './steps'

const count = (n: number) => n.toLocaleString('en-US')

/** Screen 3.7: the list is bigger than the event's plan. Offers the Event Pass when it would
 * cover the list (paid on Stripe's page), and contact otherwise. */
export function UpgradeCallout({ event, total }: { event: EventSummary; total: number }) {
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const buyable = passCovers(event, total)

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
      const { url } = await startCheckout(event.id)
      window.location.assign(url)
    } catch (error) {
      setFailure(messageOf(error))
      setBusy(false)
    }
  }

  return (
    <div className="upgrade" role="region" aria-labelledby="upgrade-title">
      <TicketIcon size={20} />
      <div className="upgrade__body">
        <p id="upgrade-title" className="upgrade__title">
          This list has {count(total)} entries. {planName(event)} covers up to {count(event.limits.entries)}.
        </p>
        {buyable ? (
          <p>
            An Event Pass covers this event up to {count(EVENT_PASS_ENTRIES)} entries for {EVENT_PASS_PRICE}, paid
            once. Checking the draw stays free for everyone either way.
          </p>
        ) : (
          <p>
            For a list this size, email us at <a href={`mailto:${CONTACT}`}>{CONTACT}</a> and we’ll set the event up.
            Checking the draw stays free for everyone either way.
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
            <a href={`mailto:${CONTACT}`} className={buttonClass()}>
              Contact us
            </a>
          )}
          <Link to={setupPath(event.id, 'entries')} className={buttonClass('ghost')}>
            <UploadIcon size={16} />
            Use a different file
          </Link>
        </div>
      </div>
    </div>
  )
}
