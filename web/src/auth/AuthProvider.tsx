import { type ReactNode, useCallback, useEffect, useState } from 'react'

import { type Account, currentAccount, setSessionEndedHandler, signOut as apiSignOut } from '../api'
import { AuthContext } from './context'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [account, setAccount] = useState<Account | null | undefined>(undefined)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let current = true
    currentAccount()
      // A sign-in that completes first wins over this (older) answer.
      .then((found) => current && setAccount((now) => (now === undefined ? found : now)))
      // Not a 401 (that's ``null``) but the server or network failing: don't pretend the
      // visitor is signed out, offer to try again.
      .catch(() => current && setFailed(true))
    return () => {
      current = false
    }
  }, [attempt])

  useEffect(() => {
    setSessionEndedHandler(() => setAccount(null))
    return () => setSessionEndedHandler(() => {})
  }, [])

  const signOut = useCallback(async () => {
    await apiSignOut()
    setAccount(null)
  }, [])

  if (failed && account === undefined) {
    return (
      <main className="centered">
        <h1 className="heading-1">Glassbowl didn’t answer</h1>
        <p className="muted">Checking whether you’re signed in failed. It’s usually brief.</p>
        <button
          type="button"
          className="button button--primary"
          onClick={() => {
            setFailed(false)
            setAttempt((n) => n + 1)
          }}
        >
          Try again
        </button>
      </main>
    )
  }
  return <AuthContext value={{ account, setAccount, signOut }}>{children}</AuthContext>
}
