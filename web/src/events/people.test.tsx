import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { routes } from '../routes'
import { fakeApi, ok, type Replies } from '../test/fakeApi'

const SIGNED_IN = { 'GET /health': ok({ status: 'ok' }), 'GET /me': ok({ id: 'a1', email: 'jo@example.com' }) }
const EVENT = {
  id: 'e1',
  name: 'Spring Fair',
  role: 'owner',
  date: null,
  time_zone: null,
  organiser: null,
  frozen_at: '2027-04-01T10:00:00Z',
  pool_root: 'ab'.repeat(32),
  plan: 'PASS',
  limits: { entries: 3000, rounds: null, operators: true, logo: true },
  retention_days: 30,
  private_deleted_at: null,
  entry_count: 0,
  round_count: 0,
  private_deletion_due: null,
  logo: null,
}
const JO = { account_id: 'a1', email: 'jo@example.com', role: 'owner' }
const CY = { account_id: 'a2', email: 'cy@example.org', role: 'operator' }

function openEvent(event: object, replies: Replies) {
  const calls = fakeApi({
    ...SIGNED_IN,
    'GET /events/e1': ok(event),
    'GET /events/e1/rounds': ok([]),
    'GET /events/e1/entries': ok({ total: 0, frozen: true, entries: [] }),
    ...replies,
  })
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/events/e1'] })} />)
  return calls
}

const people = async () => screen.findByRole('list', { name: 'People on this event' })
const press = (name: string, scope: HTMLElement = document.body) =>
  act(async () => fireEvent.click(within(scope).getByRole('button', { name })))

beforeEach(() => {
  vi.unstubAllGlobals()
})

afterEach(() => {
  cleanup()
})

test('the owner removes an operator after confirming who', async () => {
  const calls = openEvent(EVENT, {
    'GET /events/e1/members': ok([JO, CY]),
    'DELETE /events/e1/operators/a2': { status: 204 },
  })
  const list = await people()
  expect(within(list).getAllByRole('button', { name: /^Remove/ })).toHaveLength(1) // not on the owner

  await press('Remove cy@example.org', list)
  const dialog = screen.getByRole('dialog', { name: 'Remove cy@example.org?' })
  await press('Remove operator', dialog)

  expect(calls.some((c) => c.method === 'DELETE' && c.path === '/events/e1/operators/a2')).toBe(true)
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(within(list).queryByText('cy@example.org')).toBeNull()
})

test('cancelling the dialog removes nobody', async () => {
  const calls = openEvent(EVENT, { 'GET /events/e1/members': ok([JO, CY]) })
  await press('Remove cy@example.org', await people())
  await press('Cancel', screen.getByRole('dialog'))
  expect(calls.some((c) => c.method === 'DELETE')).toBe(false)
  expect(screen.getByText('cy@example.org')).toBeTruthy()
})

test('the owner adds an operator by email', async () => {
  const calls = openEvent(EVENT, {
    'GET /events/e1/members': ok([JO]),
    'POST /events/e1/operators': ok(CY),
  })
  const list = await people()
  fireEvent.change(screen.getByLabelText('Add an operator'), { target: { value: ' cy@example.org ' } })
  await press('Add operator')
  expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ email: 'cy@example.org' })
  expect(within(list).getByText('cy@example.org')).toBeTruthy()
})

test('an operator removed already, from another tab, leaves the list', async () => {
  openEvent(EVENT, {
    'GET /events/e1/members': ok([JO, CY]),
    'DELETE /events/e1/operators/a2': { status: 404, body: { error: { code: 'not_found', message: 'gone' } } },
  })
  const list = await people()
  await press('Remove cy@example.org', list)
  await press('Remove operator', screen.getByRole('dialog'))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(within(list).queryByText('cy@example.org')).toBeNull()
})

test('an operator sees who is on the event but can change nothing', async () => {
  openEvent({ ...EVENT, role: 'operator' }, { 'GET /events/e1/members': ok([JO, CY]) })
  const list = await people()
  expect(within(list).getByText('jo@example.com')).toBeTruthy()
  expect(screen.queryByRole('button', { name: /^Remove/ })).toBeNull()
  expect(screen.queryByLabelText('Add an operator')).toBeNull()
})
