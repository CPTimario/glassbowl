import { useEffect, useRef, useState } from 'react'
import { Outlet } from 'react-router'

import { useAuth } from '../auth/context'
import { Lockup } from '../components/Logo'
import { Button } from '../components/ui/Button'
import { initials } from '../initials'
import './AppLayout.css'

/** Signed-in pages: the top bar (lockup, account menu) over the page. */
export function AppLayout() {
  const { account, signOut } = useAuth()
  const [menuOpen, setMenuOpen] = useState(false)
  const [signOutFailed, setSignOutFailed] = useState(false)
  const email = account?.email ?? ''
  const accountRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!menuOpen) return
    const closeOnOutside = (event: PointerEvent) => {
      if (!accountRef.current?.contains(event.target as Node)) setMenuOpen(false)
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMenuOpen(false)
    }
    document.addEventListener('pointerdown', closeOnOutside)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOnOutside)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [menuOpen])

  return (
    <>
      <header className="topbar">
        <Lockup small />
        <div className="topbar__account" ref={accountRef}>
          <button
            type="button"
            className="avatar"
            aria-label={`Account: ${email}`}
            aria-expanded={menuOpen}
            aria-controls="account-menu"
            onClick={() => setMenuOpen((open) => !open)}
          >
            {initials(email)}
          </button>
          {menuOpen && (
            <div id="account-menu" className="account-menu">
              <p className="small muted">Signed in as</p>
              <p className="account-menu__email">{email}</p>
              <Button
                variant="secondary"
                size="small"
                onClick={() => {
                  setSignOutFailed(false)
                  signOut().catch(() => setSignOutFailed(true))
                }}
              >
                Sign out
              </Button>
              {signOutFailed && (
                <p role="alert" className="alert">
                  Signing out didn’t work. Try again in a moment.
                </p>
              )}
            </div>
          )}
        </div>
      </header>
      <Outlet />
    </>
  )
}
