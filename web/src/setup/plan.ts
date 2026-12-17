import type { EventSummary } from '../api'

/** What the Event Pass covers and costs, for the copy. The server's limits (``plans.py``) decide
 * what it covers, and the Stripe Price (``GLASSBOWL_STRIPE_EVENT_PASS_PRICE``) what it costs: keep
 * the price here in step with it. */
export const EVENT_PASS_ENTRIES = 5_000
export const EVENT_PASS_PRICE = '$9'
export const CONTACT = 'hello@glassbowl.app'

const NAMES = { FREE: 'Free', PASS: 'Event Pass', CUSTOM: 'Custom plan' } as const

export const planName = (event: EventSummary) => NAMES[event.plan]

/** "Free · up to 1,000 entries". */
export const planSummary = (event: EventSummary) =>
  `${planName(event)} · up to ${event.limits.entries.toLocaleString('en-US')} entries`

/** Whether ``total`` entries are more than the event's plan takes. */
export const overPlan = (event: EventSummary, total: number) => total > event.limits.entries

/** Whether buying the Event Pass would cover ``total`` entries: only from Free, and only up to
 * the pass's limit. Over it, the organiser contacts us instead. */
export const passCovers = (event: EventSummary, total: number) =>
  event.plan === 'FREE' && total <= EVENT_PASS_ENTRIES
