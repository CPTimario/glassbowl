import type { ReactNode } from 'react'

/** A link out of Glassbowl, in a new tab, with the ↗ the boards draw after it. */
export function ExternalLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
      <span aria-hidden="true"> ↗</span>
    </a>
  )
}
