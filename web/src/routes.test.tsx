import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { StrictMode } from 'react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { API_URL } from './api'
import { initials } from './layouts/initials'
import { routes } from './routes'

type Call = { method: string; path: string; body: unknown; headers: Record<string, string> }

/** A fake API: ``replies`` by "METHOD /path"; records every call. */
function fakeApi(replies: Record<string, { status: number; body?: unknown }>): Call[] {
  const calls: Call[] = []
  vi.stubGlobal('fetch', async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? 'GET'
    const path = url.replace(API_URL, '')
    calls.push({
      method,
      path,
      body: init.body ? JSON.parse(String(init.body)) : undefined,
      headers: (init.headers ?? {}) as Record<string, string>,
    })
    const reply = replies[`${method} ${path}`] ?? { status: 404, body: { error: { code: 'not_found', message: 'no' } } }
    return new Response(reply.body === undefined ? null : JSON.stringify(reply.body), {
      status: reply.status,
    })
  })
  return calls
}

function open(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  // StrictMode as in main.tsx: effects run twice, so a one-use link spent twice would show.
  render(
    <StrictMode>
      <RouterProvider router={router} />
    </StrictMode>,
  )
  return router
}

const HEALTHY = { status: 200, body: { status: 'ok' } }
const SIGNED_OUT = { status: 401, body: { error: { code: 'unauthenticated', message: 'sign in' } } }
const ACCOUNT = { id: 'a1', email: 'jo.smith@example.com' }
const EVENTS = {
  status: 200,
  body: [
    { id: 'e1', name: 'Spring Fair Raffle 2027', role: 'owner', frozen_at: '2027-04-01T10:00:00Z', pool_root: 'ab' },
    { id: 'e2', name: 'Parish Bazaar Draw', role: 'operator', frozen_at: null, pool_root: null },
  ],
}
const signInHeading = () => screen.findByRole('heading', { name: 'Sign in' })

beforeEach(() => {
  vi.unstubAllGlobals()
})

afterEach(() => {
  cleanup()
})

test('a signed-out visitor is sent to sign in and can ask for a link', async () => {
  const calls = fakeApi({ 'GET /health': HEALTHY, 'GET /me': SIGNED_OUT, 'POST /auth/sign-in': { status: 202 } })
  const router = open('/')
  await signInHeading()
  expect(router.state.location.pathname).toBe('/sign-in')

  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'org@example.com' } })
  fireEvent.click(screen.getByRole('button', { name: 'Email me a sign-in link' }))
  await screen.findByRole('heading', { name: 'Check your email' })
  const signIn = calls.find((c) => c.path === '/auth/sign-in')
  expect(signIn?.body).toEqual({ email: 'org@example.com' })
  expect(signIn?.headers['X-Glassbowl-Client']).toBe('web')

  fireEvent.click(screen.getByRole('button', { name: 'Send it again' }))
  await screen.findByText('Sent again. The newest link is the one to use.')
  expect(calls.filter((c) => c.path === '/auth/sign-in')).toHaveLength(2)

  fireEvent.click(screen.getByRole('button', { name: 'Use a different email' }))
  await signInHeading()
  expect(screen.getByLabelText('Email')).toHaveProperty('value', 'org@example.com')
})

test('too many links asked for says how long to wait', async () => {
  fakeApi({
    'GET /health': HEALTHY,
    'GET /me': SIGNED_OUT,
    'POST /auth/sign-in': {
      status: 429,
      body: { error: { code: 'rate_limited', message: 'too many sign-in links', details: { limit: 'sign-in links', retry_after: 610 } } },
    },
  })
  open('/sign-in')
  await signInHeading()
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'org@example.com' } })
  fireEvent.click(screen.getByRole('button', { name: 'Email me a sign-in link' }))
  expect((await screen.findByRole('alert')).textContent).toBe('Too many sign-in links were asked for. Try again in 11 minutes.')
})

test('the link signs in once and lands on the start page, then signing out works', async () => {
  const calls = fakeApi({
    'GET /health': HEALTHY,
    'GET /me': SIGNED_OUT,
    'POST /auth/sign-in/complete': { status: 200, body: ACCOUNT },
    'POST /auth/sign-out': { status: 204 },
    'GET /events': EVENTS,
  })
  const router = open('/sign-in?token=abc')
  await screen.findByRole('heading', { name: 'Your events' })
  expect(router.state.location.pathname).toBe('/')
  expect(router.state.location.search).toBe('') // the token is out of the address bar
  expect(calls.filter((c) => c.path === '/auth/sign-in/complete')).toHaveLength(1)

  fireEvent.click(screen.getByRole('button', { name: 'Account: jo.smith@example.com' }))
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Sign out' })))
  await signInHeading()
})

test('a used or expired link says so', async () => {
  fakeApi({
    'GET /health': HEALTHY,
    'GET /me': SIGNED_OUT,
    'POST /auth/sign-in/complete': {
      status: 401,
      body: { error: { code: 'invalid_sign_in_link', message: 'expired' } },
    },
  })
  open('/sign-in?token=old')
  await screen.findByText('This sign-in link has expired or was already used.')
})

test('nothing shows until the server is awake', async () => {
  let awake = false
  fakeApi({ 'GET /me': SIGNED_OUT })
  const fetchStub = globalThis.fetch
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) =>
    url.endsWith('/health') ? new Response(null, { status: awake ? 200 : 503 }) : fetchStub(url, init),
  )
  vi.useFakeTimers()
  open('/sign-in')
  expect(screen.getByText('Waking up the server…')).toBeDefined()
  awake = true
  await act(() => vi.advanceTimersByTimeAsync(2_000))
  vi.useRealTimers()
  await signInHeading()
})

test('the start page lists the events with their role and status', async () => {
  fakeApi({ 'GET /health': HEALTHY, 'GET /me': { status: 200, body: ACCOUNT }, 'GET /events': EVENTS })
  open('/')
  const spring = (await screen.findByText('Spring Fair Raffle 2027')).closest('li')
  const bazaar = screen.getByText('Parish Bazaar Draw').closest('li')
  expect(spring?.textContent).toContain('Owner')
  expect(spring?.textContent).toContain('List locked in')
  expect(spring?.querySelector('a')?.textContent).toBe('Open console')
  expect(bazaar?.textContent).toContain('Operator')
  expect(bazaar?.textContent).toContain('Setting up')
  expect(bazaar?.querySelector('a')?.getAttribute('href')).toBe('/events/e2')
  expect(screen.getByRole('button', { name: 'Account: jo.smith@example.com' }).textContent).toBe('JS')
})

test('a start page with no events says so', async () => {
  fakeApi({ 'GET /health': HEALTHY, 'GET /me': { status: 200, body: ACCOUNT }, 'GET /events': { status: 200, body: [] } })
  open('/')
  await screen.findByText('No events yet')
})

test('a session that ends while signed in goes back to sign-in', async () => {
  fakeApi({
    'GET /health': HEALTHY,
    'GET /me': { status: 200, body: ACCOUNT },
    'GET /events': { status: 401, body: { error: { code: 'unauthenticated', message: 'expired' } } },
  })
  const router = open('/')
  await signInHeading()
  expect(router.state.location.pathname).toBe('/sign-in')
})

test('when checking the session fails, it offers to try again instead of signing out', async () => {
  let up = false
  fakeApi({ 'GET /health': HEALTHY, 'GET /me': SIGNED_OUT })
  const fetchStub = globalThis.fetch
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) =>
    url.endsWith('/me') && !up ? new Response(null, { status: 502 }) : fetchStub(url, init),
  )
  open('/sign-in')
  await screen.findByText('Glassbowl didn’t answer')
  up = true
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  await signInHeading()
})

test('the design preview renders without an account or server', async () => {
  fakeApi({})
  open('/design')
  await screen.findByRole('heading', { name: 'Design system' }, { timeout: 5000 })
  expect(screen.getAllByText('Verified').length).toBeGreaterThan(0)
})

test('initials come from the email', () => {
  expect(initials('jo.smith@example.com')).toBe('JS')
  expect(initials('organiser@example.com')).toBe('O')
  expect(initials('a-b-c@example.com')).toBe('AB')
})
