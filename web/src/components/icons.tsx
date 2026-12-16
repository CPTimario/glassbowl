import type { ReactNode } from 'react'

/** Line icons from the design system: 2 px strokes in the current text colour. */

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
    <Icon size={size} viewBox={16} strokeWidth={1.33}>
      <rect x="3.333" y="7.333" width="9.333" height="6.667" rx="1.333" />
      <path d="M5.333 7.333V5.333C5.333 3.867 6.533 2.667 8 2.667C9.467 2.667 10.667 3.867 10.667 5.333V7.333" />
      <path d="M8 10V11.333" />
    </Icon>
  )
}
