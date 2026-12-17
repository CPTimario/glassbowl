import { bytesToHex, canonicalJson, concatBytes, entryLeafFromHash, hexToBytes, leafHash, parseJson, replayJson, sha256 } from 'glassbowl-draw'
import { describe, expect, test } from 'vitest'

import type { PublicResult } from '../public/publicApi'
import raw from '../../../vectors/bundles/real.json?raw'
import { resultsOf } from './fixtures/results'
import { type Bundle, verifyBundle } from './verify'

/** A real bundle, shared with glassbowl-verify (``vectors/bundles``): an event drawn against
 * drand quicknet itself (round 1 drawn; round 2 batch 1 redrawn; batch 2 revealed, voided by the
 * owner and locked in again). */
const fresh = () => parseJson(raw) as Bundle

/** ``hex`` with its last bit flipped. */
const flip = (hex: string) => hex.slice(0, -1) + (Number.parseInt(hex.at(-1)!, 16) ^ 1).toString(16)

/** drand's relays, answering with what drand published: the beacons in the real bundle. */
function relays(bundle = fresh(), { down = false, forged = false } = {}) {
  const asked: string[] = []
  const fetcher = (async (url: string) => {
    asked.push(url)
    if (down) throw new TypeError('offline')
    const round = Number(url.split('/').at(-1))
    const beacon = bundle.batches.find((b) => b.beacon?.round === round)?.beacon
    if (!beacon) return new Response('', { status: 404 })
    const signature = forged ? flip(beacon.signature) : beacon.signature
    return new Response(JSON.stringify({ round, signature, randomness: beacon.randomness }))
  }) as typeof fetch
  return { fetcher, asked }
}

/** Each check starts with no beacons known, as a fresh page does. */
const run = (bundle: Bundle, fetcher: typeof fetch, published?: readonly (PublicResult | undefined)[]) =>
  verifyBundle(bundle.event, bundle, { fetch: fetcher, published, beacons: new Map() })


/** Re-hashes the audit chain after a test changes a record, as a forger would. */
function rechain(bundle: Bundle): void {
  let previous = '0'.repeat(64)
  for (const record of bundle.audit) {
    record.prevHash = previous
    const body = canonicalJson({ eventId: bundle.event, seq: record.seq, type: record.type, at: record.at, payload: record.payload })
    record.hash = bytesToHex(sha256(concatBytes(hexToBytes(previous), body)))
    previous = record.hash
  }
}

const draws = (bundle: Bundle) => bundle.audit.filter((r) => r.type.startsWith('draw.'))

test('a real bundle checks out, with every random number fetched from drand', async () => {
  const { fetcher, asked } = relays()
  const verdict = await run(fresh(), fetcher)
  expect(verdict.problem).toBeNull()
  expect(verdict.ok).toBe(true)
  expect(verdict.beacons).toBe('drand')
  expect(verdict.batches.map((b) => `${b.round}/${b.batch} ${b.state}`)).toEqual([
    '1/1 checked',
    '2/1 checked',
    '2/2 checked',
    '2/2 checked',
  ])
  expect(asked.every((url) => url.includes('/52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971/public/'))).toBe(true)
})

test('with drand out of reach, the signatures in the bundle are checked instead', async () => {
  const bundle = fresh()
  const verdict = await run(bundle, relays(bundle, { down: true }).fetcher)
  expect(verdict.ok).toBe(true)
  expect(verdict.beacons).toBe('bundle')
})

test('a relay can withhold a beacon but not forge one', async () => {
  const verdict = await run(fresh(), relays(fresh(), { forged: true }).fetcher)
  expect(verdict.ok).toBe(true) // the forged answers are ignored; the bundle's signatures are drand's
})

describe('one entry altered', () => {
  test('its fingerprint no longer matches', async () => {
    const bundle = fresh()
    bundle.entries!.list[4]!.privateHash = 'f'.repeat(64)
    const verdict = await run(bundle, relays().fetcher)
    expect(verdict.ok).toBe(false)
    expect(verdict.problem).toBe('Entry E-0005 doesn’t match its fingerprint.')
    expect(verdict.batches.every((b) => b.state === 'unchecked')).toBe(true)
  })

  test('even with its fingerprint recomputed, the list no longer matches the locked-in root', async () => {
    const bundle = fresh()
    const entry = bundle.entries!.list[4]!
    entry.privateHash = 'f'.repeat(64)
    entry.leafHash = bytesToHex(leafHash(entryLeafFromHash(entry.id, entry.privateHash)))
    const verdict = await run(bundle, relays().fetcher)
    expect(verdict.problem).toMatch(/doesn’t match the fingerprint locked in before the draws/)
  })
})

describe('one event altered', () => {
  test('in the audit log alone, the chain breaks there', async () => {
    const bundle = fresh()
    const redraw = draws(bundle).find((r) => r.type === 'draw.redraw')!
    ;(redraw.payload.event as { reason: string }).reason = 'left early'
    const verdict = await run(bundle, relays().fetcher)
    expect(verdict.problem).toBe(`Audit record ${redraw.seq} (draw.redraw) has been changed: its fingerprint doesn’t match what it says.`)
  })

  test('in the draw log alone, it disagrees with the audit log', async () => {
    const bundle = fresh()
    ;(bundle.draws[0] as { batchSize: number }).batchSize = 4
    const verdict = await run(bundle, relays().fetcher)
    expect(verdict.problem).toBe(`Draw 1 in the draw log isn’t the one in audit record ${draws(bundle)[0]!.seq}.`)
  })

  test('rewritten everywhere and re-hashed, re-running the draws exposes it', async () => {
    const bundle = fresh()
    const redraw = draws(bundle).find((r) => r.type === 'draw.redraw')!
    const at = draws(bundle).indexOf(redraw)
    // Redraw a different winner of the same batch, in both logs, and fix up the chain.
    const batch = bundle.batches[1]!
    const other = batch.winners.find((id) => id !== batch.replacements[0]!.replacedBy)!
    ;(redraw.payload.event as { entryId: string }).entryId = other
    ;(bundle.draws[at] as { entryId: string }).entryId = other
    rechain(bundle)
    const verdict = await run(bundle, relays().fetcher)
    expect(verdict.ok).toBe(false)
    expect(verdict.problem).toMatch(/^Round 2 · Batch 1: the published winners are .*; re-running the draw gives .*\.$/)
    expect(verdict.batches.map((b) => b.state)).toEqual(['checked', 'mismatch', 'unchecked', 'unchecked'])
  })
})

describe('one beacon altered', () => {
  test('a different random number, made consistent everywhere else, isn’t drand’s', async () => {
    const bundle = fresh()
    const reveal = draws(bundle).findLast((r) => r.type === 'draw.reveal')!
    const at = draws(bundle).indexOf(reveal)
    const forged = 'ab'.repeat(32)
    ;(reveal.payload.event as { beaconRandomness: string }).beaconRandomness = forged
    ;(bundle.draws[at] as { beaconRandomness: string }).beaconRandomness = forged
    rechain(bundle)
    // Publish what the forged number draws, so only drand can tell.
    const replayed = replayJson(bundle.raffleId, bundle.entries!.list, bundle.draws)
    bundle.batches = bundle.batches.map((b, i) => ({
      ...b,
      winners: replayed[i]!.winners,
      replacements: replayed[i]!.replacements,
      beacon: i === 3 ? { ...b.beacon!, randomness: forged } : b.beacon,
    }))
    const verdict = await run(bundle, relays(fresh()).fetcher)
    expect(verdict.problem).toBe(`Round 2 · Batch 2: the random number used isn’t drand’s round ${bundle.batches[3]!.commitment.beaconRound}.`)
    expect(verdict.batches.map((b) => b.state)).toEqual(['checked', 'checked', 'checked', 'mismatch'])
  })

  test('a bundle signature that isn’t drand’s fails when drand can’t be asked', async () => {
    const bundle = fresh()
    bundle.batches[0]!.beacon!.signature = flip(bundle.batches[0]!.beacon!.signature)
    const verdict = await run(bundle, relays(bundle, { down: true }).fetcher)
    expect(verdict.problem).toMatch(/^Round 1 · Batch 1: drand’s round \d+ couldn’t be confirmed/)
  })
})

test('the results this page shows must be the bundle’s', async () => {
  const bundle = fresh()
  const published = resultsOf(bundle)
  expect((await run(bundle, relays().fetcher, published)).ok).toBe(true)
  published[3] = { ...published[3]!, winners: ['E-0001', ...published[3]!.winners.slice(1)] }
  const verdict = await run(fresh(), relays().fetcher, published)
  expect(verdict.problem).toMatch(/^Round 2 · Batch 2: this page shows E-0001, .*, but the record’s draw gives /)
})

test('a bundle in another format isn’t guessed at', async () => {
  const bundle = { ...fresh(), format: 'something-else/v9' }
  expect((await run(bundle, relays().fetcher)).problem).toMatch(/format this page can’t check/)
})

/** The bundle as it stood when its last batch had been locked in but not yet revealed. */
function endingAtCommit(): Bundle {
  const bundle = fresh()
  const commit = draws(bundle).findLast((r) => r.type === 'draw.commit')!
  bundle.audit = bundle.audit.filter((r) => r.seq <= commit.seq)
  bundle.upto = commit.seq
  bundle.draws = draws(bundle).map((r) => r.payload.event)
  bundle.batches[3] = { ...bundle.batches[3]!, status: 'COMMITTED', winners: [], replacements: [], voidReason: null, beacon: null }
  return bundle
}

describe('a bundle taken during the event', () => {
  test('ending at a batch locked in but not yet drawn checks out', async () => {
    const bundle = endingAtCommit()
    const verdict = await run(bundle, relays(fresh()).fetcher)
    expect(verdict.problem).toBeNull()
    expect(verdict.summary).toMatchObject({ batches: 4, beacons: 3 })
    expect(verdict.upto).toBe(bundle.upto)
    expect(verdict.head).toBe(bundle.audit.at(-1)!.hash)
  })

  test('a page ahead of the bundle isn’t a mismatch: only the commitment is compared', async () => {
    const bundle = endingAtCommit()
    const verdict = await run(bundle, relays(fresh()).fetcher, resultsOf(fresh()))
    expect(verdict.ok).toBe(true)
  })

  test('a page behind the bundle isn’t a mismatch either', async () => {
    const page: (PublicResult | undefined)[] = resultsOf(endingAtCommit())
    page[1] = undefined // not loaded yet
    expect((await run(fresh(), relays().fetcher, page)).ok).toBe(true)
  })

  test('a page showing a different commitment is', async () => {
    const page = resultsOf(fresh())
    page[2] = { ...page[2]!, commitmentHash: 'f'.repeat(64) }
    const verdict = await run(fresh(), relays().fetcher, page)
    expect(verdict.problem).toBe('Round 2 · Batch 2: this page shows a different batch from the record.')
    expect(verdict.at).toBe(2)
  })
})

test('a bundle for another event is refused, however sound', async () => {
  const verdict = await verifyBundle('6b0d5f7e-0000-4000-8000-000000000000', fresh(), { fetch: relays().fetcher, beacons: new Map() })
  expect(verdict.problem).toBe('This record is for a different event from the one at this address.')
})

describe('batches and records out of step', () => {
  test('an extra batch', async () => {
    const bundle = fresh()
    bundle.batches.push({ ...bundle.batches[0]! })
    expect((await run(bundle, relays().fetcher)).problem).toBe('The record lists 5 batches, but its draw log makes 4.')
  })

  test('a missing batch', async () => {
    const bundle = fresh()
    bundle.batches.pop()
    expect((await run(bundle, relays().fetcher)).problem).toBe('The record lists 3 batches, but its draw log makes 4.')
  })

  test('an audit log cut short of what the bundle claims', async () => {
    const bundle = fresh()
    bundle.audit.pop()
    expect((await run(bundle, relays().fetcher)).problem).toBe(`The record says it goes up to audit record ${bundle.upto}, but it doesn’t.`)
  })

  test('the entry list locked in twice', async () => {
    const bundle = fresh()
    const frozen = bundle.audit.find((r) => r.type === 'entries.frozen')!
    bundle.audit.push({ ...frozen, seq: bundle.upto + 1 })
    bundle.upto += 1
    rechain(bundle)
    expect((await run(bundle, relays().fetcher)).problem).toBe('The audit log locks in the entry list more than once.')
  })

  test('a batch locked in after its random number was out', async () => {
    const bundle = fresh()
    const commit = draws(bundle).find((r) => r.type === 'draw.commit')!
    commit.at = new Date(Date.parse(commit.at) + 3_600_000).toISOString()
    rechain(bundle)
    expect((await run(bundle, relays().fetcher)).problem).toMatch(/^Round 1 · Batch 1 was locked in after drand’s round .* was already out/)
  })
})

describe('where the random numbers come from', () => {
  test('a relay answering with another round is not believed', async () => {
    const bundle = fresh()
    const rounds = bundle.batches.flatMap((b) => (b.beacon ? [b.beacon] : []))
    const fetcher = (async (url: string) => {
      const round = Number(url.split('/').at(-1))
      const other = rounds.find((b) => b.round !== round)!
      return new Response(JSON.stringify(other))
    }) as typeof fetch
    const verdict = await run(bundle, fetcher)
    expect(verdict.ok).toBe(true)
    expect(verdict.beacons).toBe('bundle')
  })

  test('some from drand and some from the bundle', async () => {
    const bundle = fresh()
    const first = bundle.batches[0]!.beacon!
    const fetcher = (async (url: string) =>
      Number(url.split('/').at(-1)) === first.round ? new Response(JSON.stringify(first)) : new Response('', { status: 404 })) as typeof fetch
    const verdict = await run(bundle, fetcher)
    expect(verdict.ok).toBe(true)
    expect(verdict.beacons).toBe('mixed')
  })

  test('the bundle’s copy of a signature must be drand’s even when drand answers', async () => {
    const bundle = fresh()
    bundle.batches[0]!.beacon!.signature = flip(bundle.batches[0]!.beacon!.signature)
    expect((await run(bundle, relays(fresh()).fetcher)).problem).toMatch(/^Round 1 · Batch 1: the record’s copy of drand’s signature for round .* isn’t drand’s\.$/)
  })

  test('once drand is out of reach, later rounds aren’t asked for', async () => {
    const bundle = fresh()
    const { fetcher, asked } = relays(bundle, { down: true })
    const verdict = await run(bundle, fetcher)
    expect(verdict.beacons).toBe('bundle')
    const rounds = new Set(asked.map((url) => url.split('/').at(-1)))
    expect(rounds.size).toBeLessThanOrEqual(4) // one batch of rounds at most, never one per round after
  })
})

describe('a record that can’t be read', () => {
  test('malformed', async () => {
    const bundle = { ...fresh(), batches: null } as unknown as Bundle
    const verdict = await run(bundle, relays().fetcher)
    expect(verdict.problem).toBe('This record is incomplete or malformed: it can’t be checked.')
    expect(verdict.inconclusive).toBe(false)
  })

  test('an error in this browser is inconclusive, not a mismatch', async () => {
    const broken = new Proxy([] as (PublicResult | undefined)[], {
      get: () => {
        throw new Error('out of memory')
      },
    })
    const verdict = await run(fresh(), relays().fetcher, broken)
    expect(verdict.ok).toBe(false)
    expect(verdict.inconclusive).toBe(true)
    expect(verdict.batches.every((b) => b.state !== 'mismatch')).toBe(true)
  })
})
