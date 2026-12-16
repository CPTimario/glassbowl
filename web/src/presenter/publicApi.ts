import { API_URL } from '../api'

/** The event's public, cacheable views (``/public/events/...``): what anyone may see, needing no
 * account. The presenter polls the version and loads the index and results it points to; indexes
 * and results never change once they exist, so each is fetched once. They hold entry IDs only. */

export type PublicVersion = { version: number; index: string }

/** A round's settings, as logged in its ``round.configured`` record. */
export type PublicRound = {
  round: number
  prize: string
  winners: number
  batchSize: number
  liveView: boolean
}

export type PublicBatchStatus = 'COMMITTED' | 'REVEALED' | 'VOIDED'

export type PublicIndex = {
  version: number
  rounds: PublicRound[]
  /** Every batch made public so far, in the order they were locked in. */
  batches: { round: number; batch: number; status: PublicBatchStatus; result: string }[]
}

export type PublicReplacement = { entryId: string; replacedBy: string; reason: string }

export type PublicResult = {
  seq: number
  round: number
  batch: number
  status: PublicBatchStatus
  commitment: { beaconRound: number; batchSize: number }
  commitmentHash: string
  beacon: { round: number; randomness: string } | null
  /** Entry IDs as they stand, after any redraws, in the locked-in order. */
  winners: string[]
  /** Single-winner redraws, in order. */
  replacements: PublicReplacement[]
  voidReason: string | null
}

/** A request that hasn't answered in this long has stalled (venue Wi-Fi): give up and retry. */
const TIMEOUT_MS = 8000

/** The server couldn't be reached, or answered with an error. ``status`` 0 is no answer. */
export class PublicError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** The event has no public view: a wrong link. Only the version says so; an index or result
 * that isn't there yet is an ordinary failure, retried. */
export class MissingEvent extends Error {}

async function get(path: string, headers: Record<string, string> = {}): Promise<Response> {
  let response: Response
  try {
    // The browser's HTTP cache would answer the version poll itself; the ETag is checked here.
    response = await fetch(`${API_URL}${path}`, { headers, cache: 'no-store', signal: AbortSignal.timeout(TIMEOUT_MS) })
  } catch {
    throw new PublicError(0, 'Glassbowl can’t be reached.')
  }
  if (!response.ok && response.status !== 304) {
    throw new PublicError(response.status, `Glassbowl answered ${response.status}.`)
  }
  return response
}

export type VersionAnswer = {
  /** The new version, or ``null`` while it's still the one known. */
  moved: PublicVersion | null
  /** The server's clock minus this one's, in milliseconds, from the ``Date`` header. */
  skew: number | null
}

/** Asks for the event's public version, sending the one ``known`` so an unchanged one is a 304. */
export async function publicVersion(eventId: string, known: number | null): Promise<VersionAnswer> {
  const headers: Record<string, string> = known === null ? {} : { 'If-None-Match': `"${known}"` }
  const sent = Date.now()
  let response: Response
  try {
    response = await get(`/public/events/${encodeURIComponent(eventId)}/version`, headers)
  } catch (error) {
    if (error instanceof PublicError && (error.status === 404 || error.status === 422)) throw new MissingEvent()
    throw error
  }
  const received = Date.now()
  const date = Date.parse(response.headers.get('Date') ?? '')
  // The header has whole seconds: it was stamped somewhere in [date, date + 1 s).
  const skew = Number.isNaN(date) ? null : date + 500 - (sent + received) / 2
  const moved = response.status === 304 ? null : ((await response.json()) as PublicVersion)
  return { moved, skew }
}

/** An index or result, by the path the server gave for it. */
export async function publicView<T>(path: string): Promise<T> {
  return (await (await get(path)).json()) as T
}
