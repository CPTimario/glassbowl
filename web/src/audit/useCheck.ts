import { useCallback, useEffect, useRef, useState } from 'react'

import { publicBundle, type PublicResult } from '../public/publicApi'
import type { Bundle, Progress, Verdict } from './verify'

export type CheckState =
  | { phase: 'idle' }
  | { phase: 'running'; progress: Progress | null }
  | { phase: 'done'; verdict: Verdict; at: Date }
  | { phase: 'failed' }
  | { phase: 'unsupported' }

/** Whether this browser has what the check relies on: reading a number's exact source text from
 * JSON (so ``1.0`` isn't taken for the integer 1) and spotting broken Unicode in hashed text. */
export function browserCanCheck(): boolean {
  try {
    const source = JSON.parse('1.0', (_key, value, context?: { source?: string }) => context?.source ?? value) as unknown
    return source === '1.0' && typeof ''.isWellFormed === 'function'
  } catch {
    return false
  }
}

/** The one-click check: fetches the latest bundle and verifies it on this device. Each run is
 * started by the viewer (a whole bundle can be megabytes), and drand's beacons are kept for the
 * page's lifetime, so checking again after the next batch fetches only its new round. */
export function useCheck(eventId: string, published: () => (PublicResult | undefined)[]) {
  const [state, setState] = useState<CheckState>({ phase: 'idle' })
  const beacons = useRef(new Map())
  const run = useRef(0)

  useEffect(
    () => () => {
      run.current += 1 // a run still going when the page goes away is dropped
    },
    [],
  )

  const start = useCallback(async () => {
    const mine = ++run.current
    const current = () => run.current === mine
    if (!browserCanCheck()) {
      setState({ phase: 'unsupported' })
      return
    }
    setState({ phase: 'running', progress: null })
    try {
      // The engine (BLS12-381 included) loads only when someone checks, not with every page.
      const [{ parseJson }, { verifyBundle }, { blob }] = await Promise.all([
        import('glassbowl-draw'),
        import('./verify'),
        publicBundle(eventId),
      ])
      const bundle = parseJson(await blob.text()) as Bundle
      const verdict = await verifyBundle(eventId, bundle, {
        published: published(),
        beacons: beacons.current,
        onProgress: (progress: Progress) => {
          if (current()) setState({ phase: 'running', progress })
        },
      })
      if (current()) setState({ phase: 'done', verdict, at: new Date() })
    } catch {
      if (current()) setState({ phase: 'failed' })
    }
  }, [eventId, published])

  return { state, start }
}
