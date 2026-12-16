import { Link } from 'react-router'

import { Symbol } from '../components/Logo'

export function NotFound() {
  return (
    <main className="centered">
      <Symbol size={48} />
      <h1 className="heading-1">Page not found</h1>
      <Link to="/" className="button button--secondary">
        Go to the start page
      </Link>
    </main>
  )
}
