import { expect, test } from 'vitest'

import tokensCss from './tokens.css?raw'

/** The token values as written in tokens.css, so the checks below test what ships. */
const TOKENS = new Map(
  [...tokensCss.matchAll(/^\s*(--[\w-]+):\s*([^;]+);/gm)].map(([, name, value]) => [name, value.trim()]),
)

type Mode = 'light' | 'dark'

/** The top-level arguments of ``fn(a, b)``, keeping nested parentheses together. */
function args(value: string): string[] {
  const inner = value.slice(value.indexOf('(') + 1, value.lastIndexOf(')'))
  const parts: string[] = []
  let depth = 0
  let start = 0
  for (let i = 0; i < inner.length; i++) {
    if (inner[i] === '(') depth++
    else if (inner[i] === ')') depth--
    else if (inner[i] === ',' && depth === 0) {
      parts.push(inner.slice(start, i).trim())
      start = i + 1
    }
  }
  return [...parts, inner.slice(start).trim()]
}

/** A token's colour in a theme, as #rrggbb. */
function resolve(value: string, mode: Mode): string {
  if (value.startsWith('light-dark(')) {
    const [light, dark] = args(value)
    return resolve(mode === 'light' ? light : dark, mode)
  }
  const ref = /^var\((--[\w-]+)\)$/.exec(value)
  if (ref) {
    const next = TOKENS.get(ref[1])
    if (next === undefined) throw new Error(`no token ${ref[1]}`)
    return resolve(next, mode)
  }
  if (/^#[0-9a-f]{6}$/i.test(value)) return value.toLowerCase()
  throw new Error(`not a plain colour: ${value}`)
}

const color = (name: string, mode: Mode) => resolve(`var(--${name})`, mode)

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

const BODY = 4.5 // WCAG AA, normal text
const LARGE = 3 // WCAG AA, large text (24 px, or 18.7 px bold) and non-text UI (1.4.11)

/** Every text/background pair the components use, with the contrast it needs. Disabled
 * controls are exempt in WCAG and left out. A new colour pairing in the CSS goes here too. */
const PAIRS: [fg: string, bg: string, min: number, where: string][] = [
  ['text', 'bg', BODY, 'body text'],
  ['text', 'surface', BODY, 'text on the top bar and proof strip'],
  ['text', 'card', BODY, 'card text'],
  ['muted', 'bg', BODY, 'secondary text'],
  ['muted', 'surface', BODY, 'free badge, muted on surface'],
  ['muted', 'card', BODY, 'chip key'],
  ['primary', 'bg', BODY, 'links, secondary and ghost buttons'],
  ['primary', 'card', BODY, 'proof and chip values'],
  ['primary', 'primary-tint', BODY, 'live and locked badges, ghost hover, avatar'],
  ['on-primary', 'primary', BODY, 'primary button'],
  ['on-primary', 'primary-hover', BODY, 'primary button, hovered'],
  ['on-primary', 'primary-pressed', BODY, 'primary button, pressed'],
  ['on-accent', 'accent', BODY, 'winner card'],
  ['on-void', 'void', BODY, 'danger button'],
  ['void', 'bg', BODY, 'error messages'],
  ['void', 'void-tint', BODY, 'void badge'],
  ['verified', 'verified-tint', BODY, 'verified badge'],
  ['pending', 'pending-tint', BODY, 'pending badge, countdown detail'],
  ['text', 'pending-tint', BODY, 'countdown time'],
  ['info', 'info-tint', BODY, 'redraw badge'],
  ['bg', 'text', BODY, 'Event Pass badge'],
  ['on-void', 'danger-hover', BODY, 'danger button, hovered'],
  ['border-strong', 'bg', LARGE, 'input and segmented borders'],
  ['focus-ring', 'bg', LARGE, 'focus ring'],
]

/** The presenter is always dark: these only need to hold there. Its type scales with the
 * screen and can be small on a small one, so it's held to the body-text bar. */
const PROJECTOR_PAIRS: [fg: string, bg: string, min: number, where: string][] = [
  ['accent', 'bg', BODY, 'winner IDs'],
  ['text', 'bg', BODY, 'winner labels'],
  ['muted', 'bg', BODY, 'eyebrow'],
  ['verified', 'surface', BODY, 'proof strip claim'],
  ['primary', 'surface', BODY, 'proof strip link'],
  ['primary', 'primary-tint', BODY, 'live badge'],
]

const cases = (['light', 'dark'] as const).flatMap((mode) =>
  PAIRS.map(([fg, bg, min, where]) => ({ mode, fg, bg, min, where })),
)

test.each(cases)('$mode: $fg on $bg passes ($where)', ({ mode, fg, bg, min }) => {
  expect(contrast(color(fg, mode), color(bg, mode))).toBeGreaterThanOrEqual(min)
})

test.each(PROJECTOR_PAIRS.map(([fg, bg, min, where]) => ({ fg, bg, min, where })))(
  'projector: $fg on $bg passes ($where)',
  ({ fg, bg, min }) => {
    expect(contrast(color(fg, 'dark'), color(bg, 'dark'))).toBeGreaterThanOrEqual(min)
  },
)

test('the contrast check agrees with known values', () => {
  expect(contrast('#ffffff', '#000000')).toBeCloseTo(21)
  expect(contrast('#767676', '#ffffff')).toBeCloseTo(4.54, 2)
})
