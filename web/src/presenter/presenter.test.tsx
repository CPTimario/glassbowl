import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'

import { API_URL, type RoundState } from '../api'
import { routes } from '../routes'
import { fakeApi, ok, type Reply } from '../test/fakeApi'
import { channelName, type PresenterMessage } from './channel'
import { roundTime } from '../public/drand'
import type { PublicIndex, PublicResult, PublicRound } from '../public/publicApi'
import { initialShow, type ShowState, showReducer } from './show'
import { viewOf } from './view'

const ids = (n: number, from = 1) => Array.from({ length: n }, (_, i) => `E-${String(from + i).padStart(4, '0')}`)

const result = (seq: number, overrides: Partial<PublicResult> = {}): PublicResult => ({
  seq,
  round: 1,
  batch: 1,
  status: 'REVEALED',
  commitment: { beaconRound: 12483281, batchSize: 3 },
  commitmentHash: '9f3a71c0'.padEnd(60, '0') + 'c21e',
  beacon: { round: 12483281, randomness: 'ab' },
  winners: ids(3),
  replacements: [],
  voidReason: null,
  ...overrides,
})

const index = (version: number, results: PublicResult[], rounds: PublicRound[] = [{ round: 1, prize: 'Door prizes', winners: 3, batchSize: 3, priorWinners: 'EXCLUDE', liveView: true }]): PublicIndex => ({
  version,
  rounds,
  batches: results.map((r) => ({ round: r.round, batch: r.batch, status: r.status, result: `/public/events/e1/results/${r.seq}` })),
})

/** Index entries; each status (or ``redraw`` tag) gets its own result path, as a new record would. */
const batches = (...list: ([number, number, PublicResult['status']] | [number, number, PublicResult['status'], string])[]) =>
  list.map(([round, batch, status, tag = '']) => ({ round, batch, status, result: `/${round}/${batch}/${status}${tag}` }))

type Key = ShowState['current']
const next = (state: ShowState, screens = 1, key: Key = state.current) => showReducer(state, { type: 'next', key, screens })
const back = (state: ShowState, screens = 1, key: Key = state.current) => showReducer(state, { type: 'previous', key, screens })
const feed = (state: ShowState, ...list: Parameters<typeof batches>) => showReducer(state, { type: 'index', batches: batches(...list) })

describe('what goes on screen', () => {
  test('when the window opens, the newest batch is up', () => {
    const state = feed(initialShow, [1, 1, 'REVEALED'], [1, 2, 'REVEALED'])
    expect(state.current).toBe('1/2')
    expect(state.queue).toEqual([])
  })

  test('a batch locked in takes over at once; once revealed, Next steps through it, then back to between draws', () => {
    let state: ShowState = feed(initialShow)
    expect(state.current).toBeNull()
    state = feed(state, [1, 1, 'COMMITTED'])
    expect(state.current).toBe('1/1')
    expect(next(state)).toBe(state) // Next does nothing on a countdown
    state = feed(state, [1, 1, 'REVEALED'])
    expect(state).toMatchObject({ current: '1/1', step: 0 })
    state = next(state, 2)
    expect(state.step).toBe(1)
    state = back(state, 2)
    expect(state.step).toBe(0)
    state = next(next(state, 2), 2)
    expect(state.current).toBeNull()
  })

  test('a press meant for a batch that has already left the screen is dropped', () => {
    let state = feed(initialShow, [1, 1, 'COMMITTED'])
    state = feed(state, [1, 1, 'COMMITTED'], [1, 2, 'COMMITTED'])
    state = feed(state, [1, 1, 'REVEALED'], [1, 2, 'REVEALED'])
    expect(state).toMatchObject({ current: '1/1', queue: ['1/2'] })
    state = next(state, 1, '1/1')
    expect(state.current).toBe('1/2')
    expect(next(state, 1, '1/1')).toBe(state) // the second of a quick double press
  })

  test('batches revealed together (live view off) go up in order', () => {
    let state = feed(initialShow, [1, 1, 'COMMITTED'])
    state = feed(state, [1, 1, 'COMMITTED'], [1, 2, 'COMMITTED'])
    expect(state.current).toBe('1/2')
    state = feed(state, [1, 1, 'REVEALED'], [1, 2, 'REVEALED'])
    expect(state).toMatchObject({ current: '1/1', queue: ['1/2'] })
    state = next(state)
    expect(state).toMatchObject({ current: '1/2', queue: [] })
  })

  test('batches waiting their turn survive the next lock-in, and come before it', () => {
    let state = feed(initialShow, [1, 1, 'COMMITTED'])
    state = feed(state, [1, 1, 'COMMITTED'], [1, 2, 'COMMITTED'])
    state = feed(state, [1, 1, 'REVEALED'], [1, 2, 'REVEALED'])
    state = feed(state, [1, 1, 'REVEALED'], [1, 2, 'REVEALED'], [2, 1, 'COMMITTED'])
    expect(state).toMatchObject({ current: '2/1', queue: ['1/2'] })
    state = feed(state, [1, 1, 'REVEALED'], [1, 2, 'REVEALED'], [2, 1, 'REVEALED'])
    expect(state).toMatchObject({ current: '1/2', queue: ['2/1'] })
  })

  test('catching up after a lost connection: what was revealed meanwhile waits behind the new countdown', () => {
    let state = feed(initialShow, [1, 1, 'COMMITTED'])
    state = feed(state, [1, 1, 'REVEALED'], [1, 2, 'COMMITTED'])
    expect(state).toMatchObject({ current: '1/2', queue: ['1/1'] })
  })

  test('a batch revealed while another is up waits its turn', () => {
    let state = feed(initialShow, [1, 1, 'REVEALED'])
    state = feed(state, [1, 1, 'REVEALED'], [1, 2, 'REVEALED'])
    expect(state).toMatchObject({ current: '1/1', queue: ['1/2'] })
  })

  test('a redraw in the batch on screen updates it where it stands; one in a batch gone by brings it back', () => {
    let state = feed(initialShow, [1, 1, 'REVEALED'])
    state = next(state, 3)
    state = feed(state, [1, 1, 'REVEALED', 'redraw'])
    expect(state).toMatchObject({ current: '1/1', step: 1, queue: [] })
    state = next(next(state, 3), 3)
    expect(state.current).toBeNull()
    state = feed(state, [1, 1, 'REVEALED', 'redraw 2'])
    expect(state).toMatchObject({ current: '1/1', step: 0 })
  })

  test('a void shows at once, and the batch locked in again replaces it', () => {
    let state = feed(initialShow, [1, 1, 'COMMITTED'])
    state = feed(state, [1, 1, 'VOIDED'])
    expect(state.current).toBe('1/1')
    expect(state.known?.['1/1']).toBe('VOIDED')
    state = feed(state, [1, 1, 'VOIDED'], [1, 1, 'COMMITTED'])
    expect(state.known?.['1/1']).toBe('COMMITTED')
  })

  test('the words: round, batch, labels and proof; 10 per screen in whole-batch mode', () => {
    const big = result(9, { winners: ids(24), commitment: { beaconRound: 12483281, batchSize: 24 } })
    const idx = index(9, [big], [{ round: 1, prize: 'Raffle prizes', winners: 24, batchSize: 24, priorWinners: 'EXCLUDE', liveView: true }])
    const results = { [idx.batches[0].result]: big }
    const show: ShowState = { current: '1/1', queue: [], step: 2, known: { '1/1': 'REVEALED' }, results: {} }
    const batchMode = viewOf({ index: idx, results, show, modeOf: () => 'batch', labels: { 'E-0021': 'Santos family' } })
    expect(batchMode.screens).toBe(3)
    expect(batchMode.showing).toEqual({ round: 1, batch: 1, shown: 24, total: 24 })
    expect(batchMode.view).toMatchObject({
      kind: 'winners',
      eyebrow: 'Round 1 · Raffle prizes · Batch 1 · Winners 21–24 of 24',
      winners: [{ id: 'E-0021', label: 'Santos family' }, { id: 'E-0022' }, { id: 'E-0023' }, { id: 'E-0024' }],
      page: { at: 2, of: 3 },
      proof: 'Fingerprint 9f3a71c0…c21e · random number 12,483,281',
    })
    const oneMode = viewOf({ index: idx, results, show, modeOf: () => 'one', labels: {} })
    expect(oneMode.screens).toBe(24)
    expect(oneMode.view).toMatchObject({ eyebrow: 'Round 1 · Raffle prizes · Batch 1 · Winner 3 of 24', winners: [{ id: 'E-0003' }] })
  })

  test('a round with live view off is held after its random number is due', () => {
    const committed = result(4, { status: 'COMMITTED', beacon: null, winners: [] })
    const idx = index(4, [committed], [{ round: 1, prize: '', winners: 3, batchSize: 3, priorWinners: 'EXCLUDE', liveView: false }])
    const shown = viewOf({
      index: idx,
      results: { [idx.batches[0].result]: committed },
      show: { current: '1/1', queue: [], step: 0, known: { '1/1': 'COMMITTED' }, results: {} },
      modeOf: () => 'batch',
      labels: {},
    })
    expect(shown.view).toMatchObject({ kind: 'countdown', eyebrow: 'Round 1 · Batch 1 of 1', held: true, revealAt: roundTime(12483281) })
  })
})

// --- the page ----------------------------------------------------------------------------

const ROUND: RoundState = {
  number: 1,
  prize: 'Door prizes',
  winners: 3,
  batch_size: 3,
  alternates: 3,
  prior_winners: 'EXCLUDE',
  live_view: true,
  reveal_mode: 'batch',
  drawn: 3,
  batches: [],
}

type Public = { version: number; index: PublicIndex; results: PublicResult[] } | 'down'

/** The public views, from a state the test changes; signed in or not. */
function publicApi(state: () => Public, signedIn: boolean, more: Record<string, Reply> = {}) {
  return fakeApi({
    'GET /health': ok({ status: 'ok' }),
    'GET /me': signedIn ? ok({ id: 'a1', email: 'jo@example.com' }) : { status: 401, body: { error: { code: 'unauthenticated', message: 'Sign in' } } },
    'GET /public/events/e1/version': () => {
      const now = state()
      return now === 'down' ? { status: 502 } : ok({ version: now.version, index: `/public/events/e1/versions/${now.version}` })
    },
    ...Object.fromEntries(
      Array.from({ length: 20 }, (_, v) => [
        `GET /public/events/e1/versions/${v}`,
        () => {
          const now = state()
          return now !== 'down' && now.version === v ? ok(now.index) : { status: 404 }
        },
      ]),
    ),
    ...Object.fromEntries(
      Array.from({ length: 20 }, (_, seq) => [
        `GET /public/events/e1/results/${seq}`,
        () => {
          const now = state()
          const found = now === 'down' ? undefined : now.results.find((r) => r.seq === seq)
          return found ? ok(found) : { status: 404 }
        },
      ]),
    ),
    ...(signedIn ? {} : { 'GET /events/e1': { status: 401, body: { error: { code: 'unauthenticated', message: 'Sign in' } } } }),
    ...more,
  })
}

function open() {
  const router = createMemoryRouter(routes, { initialEntries: ['/events/e1/present'] })
  render(<RouterProvider router={router} />)
}

const key = (k: string) => act(async () => fireEvent.keyDown(window, { key: k }))

let listener: BroadcastChannel
let heard: PresenterMessage[]

beforeEach(() => {
  vi.unstubAllGlobals()
  sessionStorage.clear() // the reveal modes the console sent
  heard = []
  listener = new BroadcastChannel(channelName('e1'))
  listener.onmessage = ({ data }: MessageEvent<PresenterMessage>) => heard.push(data)
})

afterEach(() => {
  cleanup()
  listener.close()
})

const twelve = result(3, { winners: ids(12), commitment: { beaconRound: 12483281, batchSize: 12 } })
const TWELVE = { version: 3, index: index(3, [twelve], [{ round: 1, prize: 'Door prizes', winners: 12, batchSize: 12, priorWinners: 'EXCLUDE', liveView: true }]), results: [twelve] }

test('signed out: public IDs, 10 per screen, Next by keyboard, then between draws with the QR code', async () => {
  publicApi(() => TWELVE, false)
  open()
  await screen.findByText('Round 1 · Door prizes · Batch 1 · Winners 1–10 of 12')
  expect(screen.getByText('E-0010')).toBeDefined()
  expect(screen.queryByText('E-0011')).toBeNull()
  expect(screen.getByText('Screen 1 of 2')).toBeDefined()
  expect(screen.getByText('Fingerprint 9f3a71c0…c21e · random number 12,483,281')).toBeDefined()
  expect(screen.getByText('Locked in before the random number existed')).toBeDefined()
  expect(screen.getByRole('status').textContent).toBe('Live')

  await key('ArrowRight')
  expect(screen.getByText('Round 1 · Door prizes · Batch 1 · Winners 11–12 of 12')).toBeDefined()
  expect(screen.getByText('E-0012')).toBeDefined()
  await key('ArrowLeft')
  expect(screen.getByText('E-0001')).toBeDefined()
  await key(' ')
  await key('PageDown')
  expect(screen.getByRole('heading', { name: 'That’s every winner.' })).toBeDefined()
  expect(screen.getByRole('img', { name: 'QR code for the audit page' })).toBeDefined()
  expect(screen.getByText(`${window.location.host}/v/e1`)).toBeDefined()
})

test('signed in: the event name and display labels, and the console can switch the mode and press Next', async () => {
  const winners = ids(12).map((id, i) => ({ id, label: i === 0 ? 'Santos family' : id }))
  publicApi(() => TWELVE, true, {
    'GET /events/e1': ok({ id: 'e1', name: 'Spring Fair Raffle 2027', role: 'owner' }),
    'GET /events/e1/rounds/1': ok({
      ...ROUND,
      winners: 12,
      batch_size: 12,
      batches: [{ round: 1, batch: 1, status: 'REVEALED', batch_size: 12, beacon_round: 12483281, reveal_at: '', commitment_hash: '', winners, replacements: [], void_reason: null }],
    }),
  })
  open()
  await screen.findByText('Spring Fair Raffle 2027')
  await screen.findByText('Santos family')
  expect(screen.queryByText('E-0002', { selector: '.projector-winner__label' })).toBeNull() // a label that's just the ID isn't repeated

  // The window told the console it opened, and answers when asked.
  await vi.waitFor(() => expect(heard).toContainEqual({ type: 'status', online: true, showing: { round: 1, batch: 1, shown: 10, total: 12 }, more: true }))
  heard = []
  listener.postMessage({ type: 'ping' } satisfies PresenterMessage)
  await vi.waitFor(() => expect(heard.some((m) => m.type === 'status')).toBe(true))

  listener.postMessage({ type: 'reveal-modes', modes: { 1: 'one' } } satisfies PresenterMessage)
  await screen.findByText('Round 1 · Door prizes · Batch 1 · Winner 1 of 12')
  listener.postMessage({ type: 'next' } satisfies PresenterMessage)
  await screen.findByText('Round 1 · Door prizes · Batch 1 · Winner 2 of 12')
  await vi.waitFor(() => expect(heard).toContainEqual({ type: 'status', online: true, showing: { round: 1, batch: 1, shown: 2, total: 12 }, more: true }))

  // A console that reloads sends what it has (nothing picked): back to the round's saved mode,
  // on the screen the step falls on.
  listener.postMessage({ type: 'reveal-modes', modes: {} } satisfies PresenterMessage)
  await screen.findByText('Round 1 · Door prizes · Batch 1 · Winners 11–12 of 12')
})

test('the projector is dark until the console picks light, and keeps the pick when reopened', async () => {
  localStorage.clear()
  publicApi(() => TWELVE, false)
  open()
  await screen.findByText('E-0001')
  const stage = () => document.querySelector('.present.projector')
  expect(stage()?.classList.contains('projector--light')).toBe(false)

  listener.postMessage({ type: 'projector-theme', theme: 'light' } satisfies PresenterMessage)
  await vi.waitFor(() => expect(stage()?.classList.contains('projector--light')).toBe(true))
  // The console saves the pick (savedProjectorTheme); a window opened later starts with it.
  localStorage.setItem('glassbowl-projector-theme-e1', 'light')
  cleanup()
  open()
  await screen.findByText('E-0001')
  expect(stage()?.classList.contains('projector--light')).toBe(true)
  localStorage.clear()
})

test('a redraw says who replaced whom', async () => {
  const redrawn = result(6, { winners: ['E-0001', 'E-0009', 'E-0003'], replacements: [{ entryId: 'E-0002', replacedBy: 'E-0009', reason: 'no-show' }] })
  publicApi(() => ({ version: 6, index: index(6, [redrawn]), results: [redrawn] }), false)
  open()
  await screen.findByText('Round 1 · Door prizes · Batch 1 of 1 · 3 winners · E-0009 replaces E-0002')
})

test('the console’s nudge makes the window look at once, even when it has gone quiet', async () => {
  const calls = publicApi(() => TWELVE, false)
  open()
  await screen.findByText('E-0001')
  const asked = () => calls.filter((c) => c.path === '/public/events/e1/version').length
  const before = asked()
  listener.postMessage({ type: 'nudge' } satisfies PresenterMessage)
  await vi.waitFor(() => expect(asked()).toBeGreaterThan(before), { timeout: 1000 })
})

test('during a countdown the console is told nothing is on screen to step through', async () => {
  const counting = result(7, { status: 'COMMITTED', beacon: null, winners: [], commitment: { beaconRound: 99999999, batchSize: 3 } })
  publicApi(() => ({ version: 7, index: index(7, [counting]), results: [counting] }), false)
  open()
  await screen.findByText(/^Drawing in/)
  await vi.waitFor(() => expect(heard).toContainEqual({ type: 'status', online: true, showing: null, more: false }))
})

test('a lost connection says so, keeps trying, and catches up with what happened meanwhile', { timeout: 20000 }, async () => {
  const first = result(1, { status: 'COMMITTED', beacon: null, winners: [], commitment: { beaconRound: 99999999, batchSize: 3 } })
  let state: Public = { version: 1, index: index(1, [first]), results: [first] }
  publicApi(() => state, false)
  open()
  await screen.findByText('Locked in · random number 99,999,999')
  expect(screen.getByText(/^Drawing in/)).toBeDefined()
  expect(screen.getByText('Locked in · fingerprint 9f3a71c0…c21e')).toBeDefined()

  state = 'down'
  await screen.findByText('Reconnecting…', undefined, { timeout: 4000 })
  await vi.waitFor(() => expect(heard).toContainEqual(expect.objectContaining({ type: 'status', online: false })))

  const revealed = result(2)
  state = { version: 2, index: index(2, [revealed]), results: [revealed] }
  await screen.findByText('E-0002', undefined, { timeout: 8000 })
  expect(screen.getByRole('status').textContent).toBe('Live')
  expect(screen.getByText('Round 1 · Door prizes · Batch 1 of 1 · 3 winners')).toBeDefined()
})

test('a void says what happened and what comes next', async () => {
  const voided = result(5, { status: 'VOIDED', beacon: null, winners: [], voidReason: 'BeaconUnavailable' })
  publicApi(() => ({ version: 5, index: index(5, [voided]), results: [voided] }), false)
  open()
  await screen.findByText('Batch 1 is void')
  expect(screen.getByText('The random number didn’t arrive in time. We’ll lock in batch 1 again and draw in a moment.')).toBeDefined()
  expect(screen.getByText('The void stays in the public record')).toBeDefined()
})

test('a wrong link says so', async () => {
  publicApi(() => 'down', false, { 'GET /public/events/e1/version': { status: 404 } })
  open()
  await screen.findByText(/doesn’t match an event/)
})

test('the Free plan shows “Powered by Glassbowl”; a paid plan shows the organiser’s logo instead', async () => {
  const about = { name: 'Spring Fair', date: null, timeZone: null, organiser: null, entries: null }
  publicApi(() => TWELVE, false, { 'GET /public/events/e1': ok({ ...about, logo: null, badge: true }) })
  open()
  await screen.findByText('Powered by Glassbowl')
  cleanup()

  publicApi(() => TWELVE, false, {
    'GET /public/events/e1': ok({ ...about, logo: '/public/events/e1/logo/ab12', badge: false }),
  })
  open()
  await waitFor(() => expect(document.querySelector('img.present__logo')).not.toBeNull())
  expect(document.querySelector('img.present__logo')?.getAttribute('src')).toBe(`${API_URL}/public/events/e1/logo/ab12`)
  expect(screen.queryByText('Powered by Glassbowl')).toBeNull()
})
