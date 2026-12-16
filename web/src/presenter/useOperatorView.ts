import { useEffect, useState } from 'react'

import { ApiError, getEvent, getRoundState, type RevealMode } from '../api'

/** What the public views leave out and the operator's own session can fill in: the event's name,
 * each winner's display label (labels are private columns) and each round's reveal mode. The
 * presenter window opens from the console in the same browser, so the session is there; without
 * one the screen shows public IDs and the default reveal mode. */
export type OperatorView = {
  name: string | null
  /** Display labels by entry ID. */
  labels: Record<string, string>
  modes: Record<number, RevealMode>
  /** The public version these were loaded for. */
  version: number | null
  /** No session, or not on this event: public IDs and saved modes only. */
  denied: boolean
}

const EMPTY: OperatorView = { name: null, labels: {}, modes: {}, version: null, denied: false }

/** Refetched whenever the public ``version`` moves, for the ``rounds`` it has. */
export function useOperatorView(eventId: string, version: number | null, rounds: readonly number[]): OperatorView {
  const [view, setView] = useState<OperatorView>(EMPTY)
  const denied = view.denied
  const wanted = rounds.join(',')

  useEffect(() => {
    if (denied || version === null) return
    let current = true
    const numbers = wanted ? wanted.split(',').map(Number) : []
    Promise.all([getEvent(eventId), ...numbers.map((n) => getRoundState(eventId, n))])
      .then(([event, ...states]) => {
        if (!current) return
        const labels: Record<string, string> = {}
        const modes: Record<number, RevealMode> = {}
        for (const state of states) {
          modes[state.number] = state.reveal_mode
          for (const batch of state.batches) {
            for (const winner of [...batch.winners, ...batch.replacements.map((r) => r.entry)]) {
              labels[winner.id] = winner.label
            }
          }
        }
        setView({ name: event.name, labels, modes, version, denied: false })
      })
      .catch((error: unknown) => {
        // Not signed in, or not on this event: public IDs it is. Anything else, try next time.
        if (current && error instanceof ApiError && [401, 403, 404].includes(error.status)) {
          setView((was) => ({ ...was, denied: true }))
        }
      })
    return () => {
      current = false
    }
  }, [eventId, version, wanted, denied])

  return view
}
