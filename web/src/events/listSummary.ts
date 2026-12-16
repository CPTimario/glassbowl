import { useEffect, useState } from 'react'

import { listEntries } from '../api'

/** How many entries an event has and its first and last IDs, or ``null`` until known. */
export type ListSummary = { total: number; first: string | null; last: string | null }

export function useListSummary(eventId: string): { summary: ListSummary | null; failed: boolean } {
  const [summary, setSummary] = useState<ListSummary | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let current = true
    const load = async () => {
      const head = await listEntries(eventId, { limit: 1 })
      const first = head.entries[0]?.id ?? null
      const last =
        head.total > 1 ? ((await listEntries(eventId, { offset: head.total - 1, limit: 1 })).entries[0]?.id ?? null) : first
      return { total: head.total, first, last }
    }
    load()
      .then((found) => current && setSummary(found))
      .catch(() => current && setFailed(true))
    return () => {
      current = false
    }
  }, [eventId])

  return { summary, failed }
}
