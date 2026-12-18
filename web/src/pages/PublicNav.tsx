import { Link, NavLink } from 'react-router'

import { Lockup } from '../components/Logo'
import { buttonClass } from '../components/ui/buttonClass'
import { CONTACT } from '../setup/plan'
import { ThemeToggle } from '../theme/ThemeToggle'

/** The public pages' sections, linked from their nav and footer. */
const SECTIONS = [
  { label: 'How it works', to: '/#how-it-works' },
  { label: 'Pricing', to: '/pricing' },
  { label: 'Check a draw', to: '/#check-a-draw' },
] as const

/** The top of the public pages (home, pricing): the lockup, their sections, the theme toggle
 * and the way in. */
export function PublicNav() {
  return (
    <nav className="public-nav" aria-label="Glassbowl">
      <Lockup />
      <ul className="public-nav__links">
        {SECTIONS.map(({ label, to }) => (
          <li key={to}>
            {/* A section of the home page is never "the current page"; the pricing page can be. */}
            {to.includes('#') ? <Link to={to}>{label}</Link> : <NavLink to={to}>{label}</NavLink>}
          </li>
        ))}
      </ul>
      <div className="public-nav__cta">
        <ThemeToggle />
        <Link to="/sign-in" className={buttonClass('ghost')}>
          Sign in
        </Link>
        <Link to="/sign-in" className={buttonClass()}>
          Start free
        </Link>
      </div>
    </nav>
  )
}

/** The foot of the public pages. Privacy and terms join it with the GDPR work (#30). */
export function PublicFooter() {
  return (
    <footer className="public-footer">
      <p className="public-footer__brand">
        <Lockup small />
        <span className="public-footer__tagline">· Draws everyone can check</span>
      </p>
      <ul className="public-footer__links">
        {SECTIONS.map(({ label, to }) => (
          <li key={to}>
            <Link to={to}>{label}</Link>
          </li>
        ))}
        <li>
          <a href={`mailto:${CONTACT}`}>Contact</a>
        </li>
      </ul>
    </footer>
  )
}
