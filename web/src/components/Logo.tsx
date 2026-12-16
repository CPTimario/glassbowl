import { Link } from 'react-router'

/** The Glassbowl symbol: a glass bowl of marbles with the gold winning ball above it. The mark is
 * ``public/logo.svg``, the one source the favicon and app icons are generated from too
 * (``pnpm icons``); its colours are part of the mark, not the theme. Decorative here: where it
 * stands alone, the page says "Glassbowl" in text. */
export function Symbol({ size = 32 }: { size?: number }) {
  return <img src="/logo.svg" width={size} height={size} alt="" />
}

/** Symbol and wordmark, linking to the start page. */
export function Lockup({ small = false }: { small?: boolean }) {
  return (
    <Link to="/" className={small ? 'lockup lockup--small' : 'lockup'}>
      <Symbol size={small ? 24 : 32} />
      glassbowl
    </Link>
  )
}
