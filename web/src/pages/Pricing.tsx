import { Link } from 'react-router'

import { TickIcon, TicketIcon } from '../components/icons'
import { Lockup } from '../components/Logo'
import { PoolMotif } from '../components/PoolMotif'
import { buttonClass } from '../components/ui/buttonClass'
import { CONTACT_REPLY, customPlanMailto, EVENT_PASS_ENTRIES, EVENT_PASS_PRICE, FREE_ENTRIES, FREE_ROUNDS } from '../setup/plan'
import './Pricing.css'

const count = (n: number) => n.toLocaleString('en-US')

type Plan = {
  name: string
  ticket?: boolean
  price: string
  per: string
  features: string[]
  action: { label: string; to?: string; href?: string; primary?: boolean }
  featured?: boolean
}

const PLANS: Plan[] = [
  {
    name: 'Free',
    price: '$0',
    per: `up to ${count(FREE_ENTRIES)} entries`,
    features: [
      `Up to ${count(FREE_ENTRIES)} entries`,
      `Up to ${FREE_ROUNDS} rounds`,
      '1 event at a time',
      'Anyone can check every draw',
      '“Powered by Glassbowl” on screen',
    ],
    action: { label: 'Start free', to: '/sign-in' },
  },
  {
    name: 'Event Pass',
    ticket: true,
    price: EVENT_PASS_PRICE,
    per: 'per event',
    features: [
      `Up to ${count(EVENT_PASS_ENTRIES)} entries`,
      'Unlimited rounds',
      'Invite helpers to run the draw',
      'Your logo on the projector',
      'Everything in Free',
    ],
    action: { label: `Buy Event Pass · ${EVENT_PASS_PRICE}`, to: '/sign-in', primary: true },
    featured: true,
  },
  {
    name: 'Custom plan',
    ticket: true,
    price: 'By quote',
    per: 'per event',
    features: [
      `More than ${count(EVENT_PASS_ENTRIES)} entries`,
      'Unlimited rounds',
      'Invite helpers to run the draw',
      'Your logo on the projector',
      'Everything in Free',
      `A quote ${CONTACT_REPLY}`,
    ],
    action: { label: 'Contact us', href: customPlanMailto() },
  },
]

/** Screen 7.1: what each plan costs and allows. Public, and needs no server. */
export function Pricing() {
  return (
    <div className="pricing">
      <nav className="pricing__nav" aria-label="Glassbowl">
        <Lockup />
        <div className="pricing__cta">
          <Link to="/sign-in" className={buttonClass('ghost')}>
            Sign in
          </Link>
          <Link to="/sign-in" className={buttonClass()}>
            Start free
          </Link>
        </div>
      </nav>
      <main>
        <header className="pricing__hero">
          <p className="pricing__eyebrow">Pricing</p>
          <h1 className="pricing__headline">Pay per event. Small ones are free.</h1>
          <p className="pricing__lead">
            No subscription. Checking a draw is never paywalled: anyone can check any draw, on every plan.
          </p>
        </header>
        <ul className="pricing__plans">
          {PLANS.map((plan) => (
            <li key={plan.name} className={plan.featured ? 'plan plan--featured' : 'plan'}>
              <h2 className="plan__name">
                {plan.ticket && <TicketIcon size={20} />}
                {plan.name}
              </h2>
              <p className="plan__price">
                <span className="plan__amount">{plan.price}</span> <span className="plan__per">{plan.per}</span>
              </p>
              <ul className="plan__features">
                {plan.features.map((feature) => (
                  <li key={feature}>
                    <TickIcon size={20} />
                    {feature}
                  </li>
                ))}
              </ul>
              {plan.action.href ? (
                <a href={plan.action.href} className={buttonClass('secondary')}>
                  {plan.action.label}
                </a>
              ) : (
                <Link to={plan.action.to ?? '/'} className={buttonClass(plan.action.primary ? undefined : 'secondary')}>
                  {plan.action.label}
                </Link>
              )}
            </li>
          ))}
        </ul>
        <p className="pricing__footnote">
          Prices in US$, plus any VAT or sales tax due where you are. A pass belongs to one event once its list is
          locked in.
        </p>
        <p className="pricing__footnote">
          Our reseller is Polar (polar.sh), the merchant of record for every purchase: it takes the payment, charges the
          tax and handles refunds.
        </p>
      </main>
      <PoolMotif className="pricing__pool" />
    </div>
  )
}
