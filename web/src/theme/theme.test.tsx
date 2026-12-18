import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import themeScript from '../../public/theme.js?raw'
import { THEME_KEY } from './theme'
import { ThemeToggle } from './ThemeToggle'

/** Runs ``public/theme.js`` as ``index.html`` does on every visit, before the first paint. */
function loadPage() {
  const script = document.createElement('script')
  script.textContent = themeScript
  document.head.append(script)
  script.remove()
}

/** A device that prefers ``dark`` (or not), as ``matchMedia`` reports it. */
function prefersDark(dark: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: dark && query === '(prefers-color-scheme: dark)',
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }))
}

beforeEach(() => {
  localStorage.clear()
  delete document.documentElement.dataset.theme
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('with no choice saved, the toggle follows the device and pins nothing', () => {
  prefersDark(true)
  render(<ThemeToggle />)
  expect(screen.getByRole('button', { name: 'Switch to light theme' })).toBeDefined()
  expect(document.documentElement.dataset.theme).toBeUndefined()
})

test('the toggle switches the theme, and the choice is remembered', () => {
  prefersDark(false)
  render(<ThemeToggle />)
  fireEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }))
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(localStorage.getItem(THEME_KEY)).toBe('dark')
  expect(screen.getByRole('button', { name: 'Switch to light theme' })).toBeDefined()
})

test('a saved choice wins over the device setting on the next visit', () => {
  prefersDark(true)
  localStorage.setItem(THEME_KEY, 'light')
  loadPage()
  render(<ThemeToggle />)
  expect(document.documentElement.dataset.theme).toBe('light')
  expect(screen.getByRole('button', { name: 'Switch to dark theme' })).toBeDefined()
})

test('with nothing saved, the next visit pins nothing', () => {
  loadPage()
  expect(document.documentElement.dataset.theme).toBeUndefined()
})
