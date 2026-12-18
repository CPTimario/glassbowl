import { useEffect, useRef, useState } from 'react'
import { Link, NavLink } from 'react-router'

import { useSignedInHint } from '../auth/signedInHint'
import { CloseIcon, MenuIcon } from '../components/icons'
import { Lockup } from '../components/Logo'
import { buttonClass } from '../components/ui/buttonClass'
import { eventsPath } from '../paths'
import { CONTACT } from '../setup/plan'
import { ThemeToggle } from '../theme/ThemeToggle'

/** The public pages, linked from their nav and footer. */
const SECTIONS = [
  { label: 'How it works', to: '/how-it-works' },
  { label: 'Pricing', to: '/pricing' },
  { label: 'Check a draw', to: '/#check-a-draw' },
  { label: 'FAQ', to: '/faq' },
] as const

/** The legal pages, in the footer only; the data processing terms are linked from both. */
const LEGAL = [
  { label: 'Privacy', to: '/privacy' },
  { label: 'Terms', to: '/terms' },
] as const

function SectionLinks({ onFollow }: { onFollow?: () => void }) {
  return SECTIONS.map(({ label, to }) => (
    <li key={to}>
      {/* A section of the home page is never "the current page"; the other pages can be. */}
      {to.includes('#') ? (
        <Link to={to} onClick={onFollow}>
          {label}
        </Link>
      ) : (
        <NavLink to={to} onClick={onFollow}>
          {label}
        </NavLink>
      )}
    </li>
  ))
}

/** The top of the public pages: the lockup, their sections, the theme toggle and the way in. On
 * phones (Penpot 11.2, 11.3) the sections and the way in fold behind a round menu button. */
export function PublicNav() {
  const [open, setOpen] = useState(false)
  const menuButton = useRef<HTMLButtonElement>(null)
  const close = () => setOpen(false)
  // From a flag in localStorage, never a request: these pages mustn't wake the API.
  const signedIn = useSignedInHint()
  const wayIn = signedIn ? eventsPath : '/sign-in'
  const wayInLabel = signedIn ? 'Your events' : 'Sign in'
  useEffect(() => {
    if (!open) return
    // Esc closes the menu and puts focus back on its button, so the keyboard keeps its place.
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setOpen(false)
      menuButton.current?.focus()
    }
    document.addEventListener('keydown', closeOnEscape)
    return () => document.removeEventListener('keydown', closeOnEscape)
  }, [open])

  return (
    <nav className="public-nav" aria-label="Glassbowl">
      <Lockup />
      <ul className="public-nav__links">
        <SectionLinks />
      </ul>
      <div className="public-nav__cta">
        <ThemeToggle />
        <Link to={wayIn} className={buttonClass('ghost')}>
          {wayInLabel}
        </Link>
        <Link to="/sign-in" className={buttonClass()}>
          Start free
        </Link>
        <button
          ref={menuButton}
          type="button"
          className="theme-toggle public-nav__menu-button"
          aria-label="Menu"
          aria-expanded={open}
          aria-controls="public-menu"
          onClick={() => setOpen((was) => !was)}
        >
          {open ? <CloseIcon size={22} /> : <MenuIcon size={22} />}
        </button>
      </div>
      {/* Always there, so the button's aria-controls names it; following one of its links closes it. */}
      <div id="public-menu" className="public-menu" hidden={!open}>
        <ul className="public-menu__links">
          <SectionLinks onFollow={close} />
        </ul>
        <Link to="/sign-in" className={buttonClass()} onClick={close}>
          Start free
        </Link>
        <Link to={wayIn} className={buttonClass('ghost')} onClick={close}>
          {wayInLabel}
        </Link>
      </div>
    </nav>
  )
}

/** The foot of the public pages: their sections, then the privacy notice, the terms and contact. */
export function PublicFooter() {
  return (
    <footer className="public-footer">
      <div className="public-footer__inner">
        <p className="public-footer__brand">
          <Lockup small />
          <span className="public-footer__tagline">· Draws everyone can check</span>
        </p>
        <ul className="public-footer__links">
          {[...SECTIONS, ...LEGAL].map(({ label, to }) => (
            <li key={to}>
              <Link to={to}>{label}</Link>
            </li>
          ))}
          <li>
            <a href={`mailto:${CONTACT}`}>Contact</a>
          </li>
        </ul>
      </div>
    </footer>
  )
}
