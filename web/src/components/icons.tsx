import type { ReactNode } from 'react'

/** Line icons from the design system, in the current text colour: 20 and 32 px icons have 2 px
 * strokes, the 16 px ones in badges 1.5 px. */

type IconProps = { size?: number }

function Icon({ size, viewBox, strokeWidth, children }: IconProps & {
  viewBox: number
  strokeWidth: number
  children: ReactNode
}) {
  return (
    <svg
      width={size ?? viewBox}
      height={size ?? viewBox}
      viewBox={`0 0 ${viewBox} ${viewBox}`}
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  )
}

export function MailIcon({ size }: IconProps) {
  return (
    <Icon size={size} viewBox={32} strokeWidth={2}>
      <rect x="4" y="6.667" width="24" height="18.667" rx="2.667" />
      <path d="M5.333 9.333L16 17.333L26.667 9.333" />
    </Icon>
  )
}

export function ArrowLeftIcon({ size }: IconProps) {
  return (
    <Icon size={size} viewBox={20} strokeWidth={2}>
      <path d="M15.833 10H4.167" />
      <path d="M9.167 5L4.167 10L9.167 15" />
    </Icon>
  )
}

export function RedrawIcon({ size }: IconProps) {
  return (
    <Icon size={size} viewBox={20} strokeWidth={2}>
      <path d="M15.833 10C15.833 13.25 13.25 15.833 10 15.833C6.75 15.833 4.167 13.25 4.167 10C4.167 6.75 6.75 4.167 10 4.167C11.833 4.167 13.417 5 14.5 6.25" />
      <path d="M15 2.917V6.667H11.25" />
    </Icon>
  )
}

export function PlusIcon({ size }: IconProps) {
  return (
    <Icon size={size} viewBox={20} strokeWidth={2}>
      <path d="M10 4.167V15.833" />
      <path d="M4.167 10H15.833" />
    </Icon>
  )
}

export function LockIcon({ size }: IconProps) {
  return (
    <Icon size={size} viewBox={16} strokeWidth={1.5}>
      <rect x="3.333" y="7.333" width="9.333" height="6.667" rx="1.333" />
      <path d="M5.333 7.333V5.333C5.333 3.867 6.533 2.667 8 2.667C9.467 2.667 10.667 3.867 10.667 5.333V7.333" />
      <path d="M8 10V11.333" />
    </Icon>
  )
}

export function VerifiedIcon({ size }: IconProps) {
  return (
    <Icon size={size} viewBox={16} strokeWidth={1.5}>
      <path d="M8 2L12.667 4V7.333C12.667 10.333 10.667 12.667 8 14C5.333 12.667 3.333 10.333 3.333 7.333V4L8 2Z" />
      <path d="M6 8L7.333 9.333L10 6.667" />
    </Icon>
  )
}

export function VoidIcon({ size }: IconProps) {
  return (
    <Icon size={size} viewBox={16} strokeWidth={1.5}>
      <circle cx="8" cy="8" r="6" />
      <path d="M3.733 3.733L12.267 12.267" />
    </Icon>
  )
}

/** The 16 px redraw arrow for badges (``RedrawIcon`` is the 20 px one for buttons). */
export function RedrawSmallIcon({ size }: IconProps) {
  return (
    <Icon size={size} viewBox={16} strokeWidth={1.5}>
      <path d="M12.667 8C12.667 10.6 10.6 12.667 8 12.667C5.4 12.667 3.333 10.6 3.333 8C3.333 5.4 5.4 3.333 8 3.333C9.467 3.333 10.733 4 11.6 5" />
      <path d="M12 2.333V5.333H9" />
    </Icon>
  )
}

/** An entry ticket: the Event Pass. */
export function TicketIcon({ size }: IconProps) {
  return (
    <Icon size={size} viewBox={16} strokeWidth={1.5}>
      <path d="M2.667 4.667C2.667 4.267 2.933 4 3.333 4H12.667C13.067 4 13.333 4.267 13.333 4.667V6.667C12.6 6.667 12 7.267 12 8C12 8.733 12.6 9.333 13.333 9.333V11.333C13.333 11.733 13.067 12 12.667 12H3.333C2.933 12 2.667 11.733 2.667 11.333V9.333C3.4 9.333 4 8.733 4 8C4 7.267 3.4 6.667 2.667 6.667V4.667Z" />
      <path d="M9.333 5.333V6" />
      <path d="M9.333 7.667V8.333" />
      <path d="M9.333 10V10.667" />
    </Icon>
  )
}
