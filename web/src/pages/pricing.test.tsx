import { cleanup, render, screen, within } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'

import { routes } from '../routes'

afterEach(cleanup)

test('the pricing page shows each plan, needs no server, and says checking is free on all of them', async () => {
  const fetch = vi.fn()
  vi.stubGlobal('fetch', fetch)
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/pricing'] })} />)

  await screen.findByRole('heading', { name: 'Pay per event. Small ones are free.', level: 1 })
  expect(screen.getByText(/Checking a draw is never paywalled/)).toBeDefined()
  const plans = screen.getAllByRole('listitem').filter((item) => item.classList.contains('plan'))
  const [free, pass, larger] = plans.map((plan) => within(plan))
  expect(free.getByText('$0')).toBeDefined()
  expect(free.getByText('Up to 1,000 entries')).toBeDefined()
  expect(free.getByText('Up to 3 rounds')).toBeDefined()
  expect(free.getByText('2 live events at a time')).toBeDefined()
  expect(free.getByText('“Powered by Glassbowl” on screen')).toBeDefined()
  expect(pass.getByText('$9')).toBeDefined()
  expect(pass.getByText('Up to 3,000 entries')).toBeDefined()
  expect(pass.getByText('Your logo on the projector')).toBeDefined()
  expect(larger.getByRole('heading', { name: 'Larger events' })).toBeDefined()
  expect(larger.getByText('Coming soon')).toBeDefined()
  expect(larger.getByText('More than 3,000 entries')).toBeDefined()
  expect(larger.getByText('Your logo on the projector')).toBeDefined()
  expect(larger.queryByText(/quote/i)).toBeNull()
  expect(larger.queryByRole('link')).toBeNull()
  expect((larger.getByRole('button', { name: 'Not available yet' }) as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByText(/Polar \(polar.sh\), our reseller and the merchant of record, adds any VAT/)).toBeDefined()
  expect(fetch).not.toHaveBeenCalled()
  vi.unstubAllGlobals()
})
