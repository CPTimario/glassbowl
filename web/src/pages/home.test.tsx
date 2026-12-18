import { cleanup, render, screen, within } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'

import { routes } from '../routes'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('the home page pitches the draw, links to sign-in and pricing, and needs no server', async () => {
  const fetch = vi.fn()
  vi.stubGlobal('fetch', fetch)
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/'] })} />)

  await screen.findByRole('heading', { name: 'Draw winners everyone can check.', level: 1 })
  const steps = within(screen.getByRole('region', { name: 'Fair by design, not by promise.' }))
  expect(steps.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)).toEqual([
    'Lock in your list',
    'A public random number',
    'Anyone can check',
  ])
  expect(screen.getByRole('region', { name: 'Everything for the night itself.' })).toBeDefined()
  expect(screen.getByRole('region', { name: 'The audience checks the draw themselves.' })).toBeDefined()
  expect(screen.getByText('Free up to 1,000 entries. Up to 3,000: $9 per event, paid once.')).toBeDefined()
  for (const link of screen.getAllByRole('link', { name: 'Start free' })) expect(link.getAttribute('href')).toBe('/sign-in')
  expect(screen.getByRole('link', { name: 'See pricing' }).getAttribute('href')).toBe('/pricing')
  expect(screen.getByRole('button', { name: /Switch to (dark|light) theme/ })).toBeDefined()
  expect(fetch).not.toHaveBeenCalled()
})
