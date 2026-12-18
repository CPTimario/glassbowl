import { type MouseEvent, useEffect, useRef } from 'react'

import { toggleFullscreen } from './useControls'

const NEXT_KEYS = new Set([' ', 'Enter', 'ArrowRight', 'ArrowDown', 'PageDown', 'n', 'N'])
const PREVIOUS_KEYS = new Set(['ArrowLeft', 'ArrowUp', 'PageUp'])
/** A click this soon after the window came to the front was the click that brought it. */
const FOCUS_CLICK_MS = 500

/** The keyboard and clickers (which send Page Down / Page Up or the arrows); F for full screen.
 * They only step through what's drawn: nothing here ever draws. Returns the click handler for
 * the window: a click is Next too, for a mouse on the projector's computer; but not the click
 * that brings the window to the front, nor one on the audit link or a control. */
export function usePresenterControls(next: () => void, previous: () => void): (event: MouseEvent) => void {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return
      // Space and Enter on a focused button press the button, not Next.
      if ((event.key === ' ' || event.key === 'Enter') && (event.target as Element | null)?.closest?.('button')) return
      if (NEXT_KEYS.has(event.key)) next()
      else if (PREVIOUS_KEYS.has(event.key)) previous()
      else if (event.key === 'f' || event.key === 'F') toggleFullscreen()
      else return
      event.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [next, previous])

  const focusedAt = useRef(0)
  useEffect(() => {
    const onFocus = () => {
      focusedAt.current = Date.now()
    }
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [])

  return (event: MouseEvent) => {
    if ((event.target as Element).closest('a, button')) return
    if (Date.now() - focusedAt.current < FOCUS_CLICK_MS) return
    next()
  }
}
