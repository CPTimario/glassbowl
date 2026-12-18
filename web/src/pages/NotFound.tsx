import { Link } from 'react-router'

import { Lockup } from '../components/Logo'
import { ErrorPage } from '../components/PageStatus'
import { buttonClass } from '../components/ui/buttonClass'
import { ThemeToggle } from '../theme/ThemeToggle'
import '../layouts/AppLayout.css'

/** Screen 2.7: any address that matches no page. Static, so a mistyped link never wakes the API. */
export function NotFound() {
  return (
    <>
      <header className="topbar">
        <div className="topbar__place">
          <Lockup small />
        </div>
        <div className="topbar__end">
          <ThemeToggle />
        </div>
      </header>
      <ErrorPage
        heading="Page not found"
        sub="Error 404"
        title="We can’t find that page"
        action={
          <Link to="/" className={buttonClass('secondary')}>
            Go to the home page
          </Link>
        }
      >
        The link may be mistyped, or the page has moved. If you were checking a draw, ask the organiser for the event’s record
        link.
      </ErrorPage>
    </>
  )
}
