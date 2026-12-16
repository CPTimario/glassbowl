import { useCallback, useEffect, useRef, useState } from 'react'

import { MissingEvent, type PublicIndex, type PublicResult, publicVersion, publicView } from './publicApi'

/** While something is happening (a countdown, or a change in the last minute), how often to ask
 * whether the public version moved: the server answers 304 from memory. */
export const POLL_MS = 1500
/** How long "something is happening" lasts after the version last moved. */
const ACTIVE_MS = 60_000
/** When it's quiet, the wait doubles up to this, so an idle window lets the database sleep. The
 * console nudges the window when its stream brings a record, so a draw is seen at once anyway. */
const IDLE_MAX_MS = 5 * 60_000
/** After a failed poll, wait this long, doubling up to ``MAX_BACKOFF_MS``. */
const FIRST_BACKOFF_MS = 2000
const MAX_BACKOFF_MS = 15000
/** Results fetched at once, when opening or catching up on a long event. */
const CONCURRENCY = 4
/** Clock differences smaller than this are the ``Date`` header's own rounding: ignored. */
const SKEW_NOISE_MS = 1000

export type PublicState = {
  /** Whether the last poll reached the server. */
  online: boolean
  index: PublicIndex | null
  /** The newest result of each batch in the index, by its path. */
  results: Record<string, PublicResult>
  /** The event has no public view (a wrong link): polling stops. */
  missing: boolean
  /** The server's clock minus this one's, in milliseconds. */
  skew: number
}

const EMPTY: PublicState = { online: true, index: null, results: {}, missing: false, skew: 0 }

/** Polls the event's public version and loads the index and results it points to. After lost
 * connections it keeps trying, and the next version it sees has everything that happened in
 * between, so the screen catches up. Polling pauses while the window is hidden. ``setFast`` keeps
 * it polling quickly (during a countdown); ``poke`` asks at once. */
export function usePublicState(eventId: string): PublicState & { poke: () => void; setFast: (fast: boolean) => void } {
  const [state, setState] = useState<PublicState>(EMPTY)
  const fastRef = useRef(false)
  const pokeRef = useRef<() => void>(() => {})

  useEffect(() => {
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let known: number | null = null
    let results: Record<string, PublicResult> = {}
    let failures = 0
    let quiet = 0
    let movedAt = Date.now()
    let polling = false

    const poll = async () => {
      timer = undefined
      polling = true
      try {
        const { moved, skew } = await publicVersion(eventId, known)
        if (moved) {
          const index = await publicView<PublicIndex>(moved.index)
          const wanted = newestPaths(index).filter((path) => !(path in results))
          const loaded = await inBatches(wanted, (path) => publicView<PublicResult>(path))
          if (stopped) return
          results = { ...results, ...Object.fromEntries(wanted.map((path, i) => [path, loaded[i]])) }
          known = moved.version
          movedAt = Date.now()
          setState((was) => ({ ...was, online: true, index, results, skew: skewOf(skew, was.skew) }))
        } else if (failures > 0 || skew !== null) {
          setState((was) => {
            const next = skewOf(skew, was.skew)
            return was.online && next === was.skew ? was : { ...was, online: true, skew: next }
          })
        }
        failures = 0
      } catch (error) {
        if (stopped) return
        if (error instanceof MissingEvent) {
          stopped = true
          setState((was) => ({ ...was, missing: true }))
          return
        }
        failures += 1
        setState((was) => (was.online ? { ...was, online: false } : was))
      } finally {
        polling = false
      }
      schedule()
    }

    const schedule = () => {
      if (stopped || timer !== undefined || document.hidden) return
      let wait: number
      if (failures > 0) {
        wait = Math.min(FIRST_BACKOFF_MS * 2 ** (failures - 1), MAX_BACKOFF_MS)
      } else if (fastRef.current || Date.now() - movedAt < ACTIVE_MS) {
        quiet = 0
        wait = POLL_MS
      } else {
        quiet += 1
        wait = Math.min(POLL_MS * 2 ** quiet, IDLE_MAX_MS)
      }
      timer = setTimeout(() => void poll(), wait)
    }

    // Ask now rather than wait: back from hidden, back online, or nudged.
    const now = () => {
      if (document.hidden || stopped || polling) return
      clearTimeout(timer)
      quiet = 0
      timer = setTimeout(() => void poll(), 0)
    }
    pokeRef.current = () => {
      movedAt = Date.now() // something is happening: poll quickly for a while
      now()
    }

    timer = setTimeout(() => void poll(), 0)
    document.addEventListener('visibilitychange', now)
    window.addEventListener('online', now)
    return () => {
      stopped = true
      clearTimeout(timer)
      pokeRef.current = () => {}
      document.removeEventListener('visibilitychange', now)
      window.removeEventListener('online', now)
    }
  }, [eventId])

  const poke = useCallback(() => pokeRef.current(), [])
  const setFast = useCallback((fast: boolean) => {
    if (fast && !fastRef.current) pokeRef.current() // a countdown started: don't wait out an idle pause
    fastRef.current = fast
  }, [])
  return { ...state, poke, setFast }
}

/** Each batch's newest result path: a batch voided and locked in again keeps its number, and
 * only its latest commitment matters on screen. */
function newestPaths(index: PublicIndex): string[] {
  const newest = new Map<string, string>()
  for (const batch of index.batches) newest.set(`${batch.round}/${batch.batch}`, batch.result)
  return [...newest.values()]
}

async function inBatches<T>(items: string[], load: (item: string) => Promise<T>): Promise<T[]> {
  const out: T[] = []
  for (let i = 0; i < items.length; i += CONCURRENCY) {
    out.push(...(await Promise.all(items.slice(i, i + CONCURRENCY).map(load))))
  }
  return out
}

function skewOf(measured: number | null, was: number): number {
  if (measured === null) return was
  return Math.abs(measured) < SKEW_NOISE_MS ? 0 : Math.round(measured)
}
