export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'danger-ghost'
export type ButtonSize = 'default' | 'small'

/** The classes for a button, also for links that look like one (``<Link className=…>``). */
export function buttonClass(variant: ButtonVariant = 'primary', size: ButtonSize = 'default'): string {
  return ['button', `button--${variant}`, size === 'small' && 'button--small'].filter(Boolean).join(' ')
}
