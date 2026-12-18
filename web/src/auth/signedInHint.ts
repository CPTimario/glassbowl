import { useSyncExternalStore } from 'react'

/** A hint that this browser has a signed-in session (#87), so the public pages, which never call
 * the API, can show "Your events" instead of "Sign in". The session cookie is ``HttpOnly``, so
 * this flag in ``localStorage`` is all they can know: it is set on sign-in and cleared on sign-out,
 * account deletion and a 401, and a stale one just sends the visitor on to sign-in. */
export const SIGNED_IN_KEY = 'glassbowl-signed-in'

export function setSignedInHint(signedIn: boolean): void {
  try {
    if (signedIn) localStorage.setItem(SIGNED_IN_KEY, '1')
    else localStorage.removeItem(SIGNED_IN_KEY)
  } catch {
    // Storage blocked: the public pages keep showing "Sign in".
  }
}

function read(): boolean {
  try {
    return localStorage.getItem(SIGNED_IN_KEY) === '1'
  } catch {
    return false
  }
}

function subscribe(onChange: () => void): () => void {
  // Another tab signing in or out changes the flag here too.
  window.addEventListener('storage', onChange)
  return () => window.removeEventListener('storage', onChange)
}

export function useSignedInHint(): boolean {
  return useSyncExternalStore(subscribe, read, () => false)
}
