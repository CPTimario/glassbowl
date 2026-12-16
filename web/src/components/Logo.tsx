import { Link } from 'react-router'

/** The Glassbowl symbol: a glass bowl of marbles with the gold winning ball above it. Brand
 * colours are part of the mark, so they're fixed here rather than taken from the theme. */
export function Symbol({ size = 32 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden="true">
      <path d="M4 12C4 21.5 9.25 28 16 28C22.75 28 28 21.5 28 12Z" fill="#E0F4F2" />
      <g fill="#FFFFFF" stroke="#0A6F6A" strokeWidth="1">
        <circle cx="11.25" cy="22.25" r="2.1" />
        <circle cx="16" cy="24" r="2.1" />
        <circle cx="20.75" cy="22" r="2.1" />
      </g>
      <path d="M7 15C7.2 16.75 7.65 18.25 8.4 19.5" stroke="#FFFFFF" strokeWidth="1.25" strokeLinecap="round" />
      <path
        d="M1.75 12H4C4 21.5 9.25 28 16 28C22.75 28 28 21.5 28 12H30.25"
        stroke="#0A6F6A"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="16" cy="9.5" r="4.25" fill="#F2B33D" stroke="#A86A00" strokeWidth="0.6" />
    </svg>
  )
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
