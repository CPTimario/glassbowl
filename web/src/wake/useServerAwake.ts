import { useEffect, useState } from 'react'

import { healthy } from '../api'

export const RETRY_MS = 2_000
export const KEEP_WARM_MS = 10 * 60_000

/** Whether the API has answered ``/health`` yet. The free API instance sleeps after 15 idle
 * minutes and takes a while to wake, so the app pings it until it answers, then every
 * ``KEEP_WARM_MS`` while the tab is visible, so it doesn't fall asleep mid-event, and as soon as a
 * hidden tab is shown again, since the server may have slept meanwhile. */
export function useServerAwake(ping: () => Promise<boolean> = healthy): boolean {
  const [awake, setAwake] = useState(false)

  useEffect(() => {
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined

    const wake = async () => {
      while (!stopped && !(await ping())) {
        await new Promise((resolve) => {
          timer = setTimeout(resolve, RETRY_MS)
        })
      }
      if (!stopped) setAwake(true)
    }
    void wake()

    const pingIfVisible = () => {
      if (document.visibilityState === 'visible') void ping()
    }
    const keepWarm = setInterval(pingIfVisible, KEEP_WARM_MS)
    document.addEventListener('visibilitychange', pingIfVisible)

    return () => {
      stopped = true
      clearTimeout(timer)
      clearInterval(keepWarm)
      document.removeEventListener('visibilitychange', pingIfVisible)
    }
  }, [ping])

  return awake
}
