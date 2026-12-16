import type { ButtonHTMLAttributes } from 'react'

import { type ButtonSize, type ButtonVariant, buttonClass } from './buttonClass'

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant
  size?: ButtonSize
}

/** Primary for the one main action on a screen, secondary and ghost for the rest, danger for
 * voiding. ``type`` defaults to ``button``, so a button inside a form doesn't submit it by
 * accident; pass ``type="submit"`` for the one that should. */
export function Button({ variant, size, className, type = 'button', ...rest }: ButtonProps) {
  const classes = buttonClass(variant, size)
  return <button type={type} className={className ? `${classes} ${className}` : classes} {...rest} />
}
