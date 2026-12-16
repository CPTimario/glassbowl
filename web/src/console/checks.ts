/** The pre-draw check (screen 4.1): this device's connection, the server's reach to drand, and
 * the presenter window. */
import { useCallback, useEffect, useState } from 'react'

import { API_URL, drawCheck } from '../api'
import { type PresenterMessage, presenterChannel } from '../presenter/channel'

const PINGS = 3
const SLOW_MS = 1500
const PRESENTER_WAIT_MS = 800

type Outcome = 'checking' | 'ok' | 'warning'
export type Check = { outcome: Outcome; title: string; detail: string }

export type CheckResults = { device: Check; beacon: Check; presenter: Check }

const CHECKING: CheckResults = {
  device: { outcome: 'checking', title: 'Checking this device’s connection…', detail: '' },
  beacon: { outcome: 'checking', title: 'Checking the random number service…', detail: '' },
  presenter: { outcome: 'checking', title: 'Looking for the presenter window…', detail: '' },
}

/** Round trips to the API's ``/health``, which doesn't touch the database. */
async function checkDevice(): Promise<Check> {
  const times: number[] = []
  let failed = 0
  for (let i = 0; i < PINGS; i++) {
    const started = performance.now()
    try {
      const response = await fetch(`${API_URL}/health`, { cache: 'no-store' })
      if (!response.ok) throw new Error(String(response.status))
      times.push(performance.now() - started)
    } catch {
      failed++
    }
  }
  const slowest = Math.round(Math.max(0, ...times))
  if (failed === PINGS) {
    return {
      outcome: 'warning',
      title: 'This device can’t reach Glassbowl',
      detail: 'Check the Wi-Fi or switch networks, then run the checks again. There is no offline mode.',
    }
  }
  if (failed > 0 || slowest > SLOW_MS) {
    return {
      outcome: 'warning',
      title: 'This device’s connection is unstable',
      detail: `${failed > 0 ? 'Some requests failed' : `A request took ${slowest} ms`}. Move closer to the Wi-Fi or switch networks, then run the checks again.`,
    }
  }
  const typical = Math.round([...times].sort((a, b) => a - b)[Math.floor(times.length / 2)])
  return { outcome: 'ok', title: 'This device can reach Glassbowl', detail: `Steady connection · ${typical} ms` }
}

async function checkBeacon(eventId: string): Promise<Check> {
  const unreachable: Check = {
    outcome: 'warning',
    title: 'Glassbowl can’t reach the random number',
    detail: 'The public random number service didn’t answer. A batch can’t be drawn without it: wait a moment and run the checks again.',
  }
  try {
    const check = await drawCheck(eventId)
    if (!check.beacon_reachable || !check.latest_at) return unreachable
    const ago = Math.max(0, Math.round((Date.now() - Date.parse(check.latest_at)) / 1000))
    return {
      outcome: 'ok',
      title: 'Glassbowl can reach the random number',
      detail: ago <= 1 ? 'The public random number service answered just now.' : `The public random number service answered ${ago} seconds ago.`,
    }
  } catch {
    return unreachable
  }
}

/** Asks the presenter window to answer; it says whether it's open and can reach the server. */
function checkPresenter(eventId: string): Promise<Check> {
  const closed: Check = {
    outcome: 'warning',
    title: 'The presenter window isn’t open yet',
    detail: 'Open it on the projector screen so the room sees each batch as it’s drawn.',
  }
  const channel = presenterChannel(eventId)
  if (!channel) return Promise.resolve(closed)
  return new Promise((resolve) => {
    const finish = (check: Check) => {
      clearTimeout(timer)
      channel.close()
      resolve(check)
    }
    const timer = setTimeout(() => finish(closed), PRESENTER_WAIT_MS)
    channel.onmessage = ({ data }: MessageEvent<PresenterMessage>) => {
      if (data.type !== 'status') return
      finish(
        data.online
          ? { outcome: 'ok', title: 'The presenter window is open', detail: 'It’s connected and ready to show each batch.' }
          : {
              outcome: 'warning',
              title: 'The presenter window can’t reach Glassbowl',
              detail: 'Check the projector computer’s connection, then run the checks again.',
            },
      )
    }
    channel.postMessage({ type: 'ping' } satisfies PresenterMessage)
  })
}

/** Runs the three checks; ``run`` runs them again. */
export function usePreDrawCheck(eventId: string): { results: CheckResults; running: boolean; run: () => void } {
  const [results, setResults] = useState<CheckResults>(CHECKING)
  const [running, setRunning] = useState(true)
  const [round, setRound] = useState(0)

  useEffect(() => {
    let current = true
    void Promise.all([checkDevice(), checkBeacon(eventId), checkPresenter(eventId)]).then(
      ([device, beacon, presenter]) => {
        if (!current) return
        setResults({ device, beacon, presenter })
        setRunning(false)
      },
    )
    return () => {
      current = false
    }
  }, [eventId, round])

  const run = useCallback(() => {
    setResults(CHECKING)
    setRunning(true)
    setRound((n) => n + 1)
  }, [])
  return { results, running, run }
}

/** Whether drawing makes sense: the presenter window is a warning only, the rest must pass. */
export const canDraw = (results: CheckResults) =>
  results.device.outcome === 'ok' && results.beacon.outcome === 'ok'

