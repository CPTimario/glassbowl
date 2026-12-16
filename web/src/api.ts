/** The Glassbowl API. The session is an HttpOnly cookie the browser sends along; this code never
 * sees it. Every request carries the client header the API's CSRF guard asks for. */

export const API_URL: string = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

const CLIENT_HEADER = { 'X-Glassbowl-Client': 'web' }

export type Account = { id: string; email: string }

/** An error response: ``{"error": {"code", "message", "details"?}}``. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

let onSessionEnded: () => void = () => {}

/** Called when a signed-in request is refused with 401: the session expired or was signed out
 * elsewhere. The auth provider sets it to clear the account. */
export function setSessionEndedHandler(handler: () => void): void {
  onSessionEnded = handler
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    method,
    credentials: 'include',
    headers: body === undefined ? CLIENT_HEADER : { ...CLIENT_HEADER, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    if (response.status === 401 && path !== '/me' && !path.startsWith('/auth/')) onSessionEnded()
    const error = await response.json().catch(() => null)
    throw new ApiError(
      response.status,
      error?.error?.code ?? 'http_error',
      error?.error?.message ?? `the server answered ${response.status}`,
    )
  }
  return response.status === 204 || response.status === 202
    ? (undefined as T)
    : ((await response.json()) as T)
}

/** Whether the API is up and answering (it sleeps when idle and takes a while to wake). */
export async function healthy(): Promise<boolean> {
  try {
    const response = await fetch(`${API_URL}/health`)
    return response.ok
  } catch {
    return false
  }
}

/** The signed-in account, or ``null`` when signed out. */
export async function currentAccount(): Promise<Account | null> {
  try {
    return await request<Account>('GET', '/me')
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null
    throw error
  }
}

export const requestSignIn = (email: string) => request<void>('POST', '/auth/sign-in', { email })

export const completeSignIn = (token: string) =>
  request<Account>('POST', '/auth/sign-in/complete', { token })

export const signOut = () => request<void>('POST', '/auth/sign-out')

export type Role = 'owner' | 'operator'

/** An event the account owns or helps run, as ``GET /events`` lists it. */
export type EventSummary = {
  id: string
  name: string
  role: Role
  /** When the entry list was locked in, or ``null`` while it's still being set up. */
  frozen_at: string | null
  pool_root: string | null
}

export const listEvents = () => request<EventSummary[]>('GET', '/events')
