import { vi } from 'vitest'

import { API_URL } from '../api'

export type Call = { method: string; path: string; body: unknown; headers: Record<string, string> }
export type Reply = { status: number; body?: unknown }
export type Replies = Record<string, Reply | ((call: Call) => Reply)>

/** A fake API. A reply is looked up by "METHOD /path?query", then by "METHOD /path". */
export function fakeApi(replies: Replies): Call[] {
  const calls: Call[] = []
  vi.stubGlobal('fetch', async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? 'GET'
    const path = url.replace(API_URL, '')
    const body =
      init.body instanceof FormData ? Object.fromEntries(init.body) : init.body ? JSON.parse(String(init.body)) : undefined
    const call = { method, path, body, headers: (init.headers ?? {}) as Record<string, string> }
    calls.push(call)
    const found = replies[`${method} ${path}`] ?? replies[`${method} ${path.split('?')[0]}`]
    const reply = (typeof found === 'function' ? found(call) : found) ?? {
      status: 404,
      body: { error: { code: 'not_found', message: 'no such thing' } },
    }
    return new Response(reply.body === undefined ? null : JSON.stringify(reply.body), { status: reply.status })
  })
  return calls
}

export const ok = (body?: unknown): Reply => ({ status: 200, body })
