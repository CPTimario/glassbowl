import type { RevealMode } from '../api'

/** What the console and the presenter window (``/events/:id/present``, issue #21) say to each
 * other. They run in the same browser, so they talk over a ``BroadcastChannel`` named per event;
 * nothing goes through the server.
 *
 * - ``ping``: the console asks whether a presenter window is open; each open one answers with
 *   ``status``.
 * - ``status``: sent by the presenter window when it opens, when asked, and whenever what it
 *   shows or its connection changes.
 * - ``closed``: sent by the presenter window as it closes (``pagehide``).
 * - ``reveal-mode``: the operator picked how the presenter shows a round's batches. */
export type PresenterMessage =
  | { type: 'ping' }
  | { type: 'closed' }
  | { type: 'reveal-mode'; round: number; mode: RevealMode }
  | {
      type: 'status'
      /** Whether the presenter window can reach the server. */
      online: boolean
      /** The batch on screen and how many of its winners are shown so far. */
      showing: { round: number; batch: number; shown: number; total: number } | null
    }

export type PresenterStatus = Extract<PresenterMessage, { type: 'status' }>

export const channelName = (eventId: string) => `glassbowl-presenter-${eventId}`

export const presenterPath = (eventId: string) => `/events/${encodeURIComponent(eventId)}/present`

/** Opens the presenter window, or brings it to the front if it's open. */
export function openPresenter(eventId: string) {
  window.open(presenterPath(eventId), `glassbowl-presenter-${eventId}`, 'popup')
}

/** The channel to the presenter window, or ``null`` where the browser has none. */
export function presenterChannel(eventId: string): BroadcastChannel | null {
  return typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel(channelName(eventId))
}
