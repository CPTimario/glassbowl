import { Link } from 'react-router'

import { Symbol } from '../components/Logo'
import { buttonClass } from '../components/ui/buttonClass'

export function NotFound() {
  return (
    <main className="centered">
      <Symbol size={48} />
      <h1 className="heading-1">Page not found</h1>
      <Link to="/" className={buttonClass('secondary')}>
        Go to the start page
      </Link>
    </main>
  )
}
