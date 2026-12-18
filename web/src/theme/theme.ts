import { useCallback, useSyncExternalStore } from 'react'

/** The app's colour theme (#81): the device setting until the person picks one with the toggle;
 * then their choice, kept in ``localStorage`` and set on ``<html data-theme>``, where CSS reads it
 * (``public/theme.js`` sets it again on the next visit before the first paint). */
export type Theme = 'light' | 'dark'

export const THEME_KEY = 'glassbowl-theme'

const DARK_QUERY = '(prefers-color-scheme: dark)'

const listeners = new Set<() => void>()

function saved(): Theme | null {
  try {
    const value = localStorage.getItem(THEME_KEY)
    return value === 'light' || value === 'dark' ? value : null
  } catch {
    return null
  }
}

function systemTheme(): Theme {
  return window.matchMedia(DARK_QUERY).matches ? 'dark' : 'light'
}

/** The theme in force: the saved choice, or the device's. */
export function currentTheme(): Theme {
  return saved() ?? systemTheme()
}

/** Pins the theme, remembers it, and tells every toggle. */
export function chooseTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme
  try {
    localStorage.setItem(THEME_KEY, theme)
  } catch {
    // Storage blocked: the choice lasts until the page is closed.
  }
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  const media = window.matchMedia(DARK_QUERY)
  media.addEventListener('change', listener)
  // Another tab picked a theme: follow it here too.
  const onStorage = (event: StorageEvent) => {
    if (event.key !== THEME_KEY) return
    const theme = saved()
    if (theme) document.documentElement.dataset.theme = theme
    else delete document.documentElement.dataset.theme
    listener()
  }
  window.addEventListener('storage', onStorage)
  return () => {
    listeners.delete(listener)
    media.removeEventListener('change', listener)
    window.removeEventListener('storage', onStorage)
  }
}

/** The theme in force, and a way to switch to the other one. */
export function useTheme(): { theme: Theme; toggle: () => void } {
  // On the server (the build's pre-render) and while hydrating, light: the device's setting is
  // only known in the browser, which renders again with it straight after.
  const theme = useSyncExternalStore(subscribe, currentTheme, () => 'light' as const)
  const toggle = useCallback(() => chooseTheme(currentTheme() === 'dark' ? 'light' : 'dark'), [])
  return { theme, toggle }
}
