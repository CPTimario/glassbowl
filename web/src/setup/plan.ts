import type { EventSummary } from '../api'

/** What each plan allows and the Event Pass costs, for the copy (the pricing page). The server's limits (``rules/plans.py``) decide
 * what it covers, and the Event Pass product's price in Polar (``GB_POLAR_EVENT_PASS_PRODUCT``) what it costs: keep
 * the price here in step with it. */
export const FREE_ENTRIES = 1_000
export const FREE_ROUNDS = 3
export const EVENT_PASS_ENTRIES = 3_000
export const EVENT_PASS_PRICE = '$9'
export const CONTACT = 'hello@glassbowl.app'
/** How soon we answer a request for a custom plan: keep in step with ``CONTACT_REPLY`` in the server's ``rules/plans.py``. */
export const CONTACT_REPLY = 'within one working day'

/** A mailto link for a custom plan, naming the event so the quote and the grant can name it too. */
export const customPlanMailto = (event?: { id: string; name: string }) =>
  `mailto:${CONTACT}?subject=${encodeURIComponent(event ? `Custom plan for ${event.name} (${event.id})` : 'Custom plan')}`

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
