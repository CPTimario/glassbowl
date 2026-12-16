import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { KEEP_WARM_MS, RETRY_MS, useServerAwake } from './useServerAwake'

function Probe({ ping }: { ping: () => Promise<boolean> }) {
  return <p>{useServerAwake(ping) ? 'awake' : 'waking'}</p>
}

beforeEach(() => {
  vi.useFakeTimers()
})

afterEach(() => {
  vi.useRealTimers()
})

test('pings until the server answers, then every ten minutes while the tab is visible', async () => {
  const answers = [false, false, true]
  const ping = vi.fn(async () => answers.shift() ?? true)
  render(<Probe ping={ping} />)
  expect(screen.getByText('waking')).toBeDefined()

  await act(() => vi.advanceTimersByTimeAsync(2 * RETRY_MS))
  expect(screen.getByText('awake')).toBeDefined()
  expect(ping).toHaveBeenCalledTimes(3)

  await act(() => vi.advanceTimersByTimeAsync(KEEP_WARM_MS))
  expect(ping).toHaveBeenCalledTimes(4)

  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
  await act(() => vi.advanceTimersByTimeAsync(KEEP_WARM_MS))
  expect(ping).toHaveBeenCalledTimes(4) // a hidden tab doesn't keep the server up

  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
  expect(ping).toHaveBeenCalledTimes(5) // shown again: wake it now, not in ten minutes
})

test('stops pinging once unmounted', async () => {
  const ping = vi.fn(async () => false)
  const { unmount } = render(<Probe ping={ping} />)
  await act(() => vi.advanceTimersByTimeAsync(RETRY_MS))
  unmount()
  const calls = ping.mock.calls.length
  await act(() => vi.advanceTimersByTimeAsync(5 * RETRY_MS + KEEP_WARM_MS))
  expect(ping).toHaveBeenCalledTimes(calls)
})
