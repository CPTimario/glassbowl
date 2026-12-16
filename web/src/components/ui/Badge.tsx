import type { ReactNode } from 'react'

import { LockIcon, RedrawSmallIcon, TicketIcon, VerifiedIcon, VoidIcon } from '../icons'

export type BadgeKind =
  | 'verified'
  | 'void'
  | 'pending'
  | 'redraw'
  | 'live'
  | 'free'
  | 'pass'
  | 'locked'
  | 'neutral'

const DEFAULTS: Record<BadgeKind, { label: string; icon?: ReactNode }> = {
  verified: { label: 'Verified', icon: <VerifiedIcon /> },
  void: { label: 'Void', icon: <VoidIcon /> },
  pending: { label: 'Pending', icon: <LockIcon /> },
  redraw: { label: 'Redraw', icon: <RedrawSmallIcon /> },
  live: { label: 'Live', icon: <span className="badge__dot" /> },
  free: { label: 'Free' },
  pass: { label: 'Event Pass', icon: <TicketIcon /> },
  locked: { label: 'List locked in', icon: <LockIcon /> },
  neutral: { label: '' },
}

/** A status or plan badge. The label defaults to the kind's (``Verified``, ``Void``, …); pass
 * children for a longer one, such as "Redraw · no-show". */
export function Badge({
  kind,
  size = 'default',
  children,
}: {
  kind: BadgeKind
  size?: 'default' | 'small'
  children?: ReactNode
}) {
  const { label, icon } = DEFAULTS[kind]
  const classes = ['badge', `badge--${kind}`, size === 'small' && 'badge--small'].filter(Boolean)
  return (
    <span className={classes.join(' ')}>
      {icon}
      {children ?? label}
    </span>
  )
}
