import { useCallback } from 'react'

import { listEntries } from '../api'
import { useLoaded } from '../lib/useLoaded'

/** How many entries an event has and its first and last IDs, or ``null`` until known. */
export type ListSummary = { total: number; first: string | null; last: string | null }

export function useListSummary(eventId: string): { summary: ListSummary | null; failed: boolean } {
  const load = useCallback(async (): Promise<ListSummary> => {
    const head = await listEntries(eventId, { limit: 1 })
    const first = head.entries[0]?.id ?? null
    const last =
      head.total > 1 ? ((await listEntries(eventId, { offset: head.total - 1, limit: 1 })).entries[0]?.id ?? null) : first
    return { total: head.total, first, last }
  }, [eventId])
  const { value: summary, failed } = useLoaded(load)
  return { summary, failed }
}
