import { expect, test } from 'vitest'

/** Every stylesheet and component, as text. */
const SOURCES = import.meta.glob(['../**/*.css', '../**/*.tsx', '../**/*.ts'], {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>

/** Raw colours belong in the tokens only (and the logo, public/logo.svg, outside src). */
const ALLOWED = new Set(['./tokens.css'])

const RAW_COLOUR =
  /#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?|hwb|ok(?:lch|lab)|lch|lab|color|color-mix)\(|(?:[:\s"']|^)(?:white|black|red|green|blue|gr[ae]y|orange|yellow|purple|pink|silver|navy|teal|gold)(?=[\s;"',)]|$)/gi

/** The text with comments blanked out (line numbers kept), so prose like "the gold ball"
 * isn't mistaken for a colour. */
function withoutComments(text: string): string {
  return text
    .replace(/\/\*[\s\S]*?\*\//g, (comment) => comment.replace(/[^\n]/g, ' '))
    .replace(/(^|[^:])\/\/.*$/gm, '$1')
}

test('no page or component uses a colour that is not a token', () => {
  const offenders = Object.entries(SOURCES)
    .filter(([path]) => !ALLOWED.has(path) && !/\.test\.tsx?$/.test(path))
    .flatMap(([path, text]) =>
      withoutComments(text)
        .split('\n')
        .map((line, i) => ({ line, i }))
        .filter(({ line }) => line.match(RAW_COLOUR))
        .map(({ line, i }) => `${path}:${i + 1}: ${line.trim()}`),
    )
  expect(offenders).toEqual([])
})

test('the check looks at the files it should', () => {
  expect(Object.keys(SOURCES)).toContain('./components.css')
  expect(Object.keys(SOURCES)).toContain('../pages/Events.tsx')
  expect(SOURCES['./components.css']).toContain('var(--primary)') // text, not an empty stub
  expect(SOURCES['./tokens.css']).toMatch(RAW_COLOUR) // and the scan would catch a raw colour
  for (const raw of ['color: white;', 'fill="black"', 'oklab(0.5 0 0)', 'color-mix(in srgb, red, blue)']) {
    expect(raw).toMatch(RAW_COLOUR)
  }
  expect(withoutComments('/* the gold ball */ a {}\n// red\nb')).not.toMatch(RAW_COLOUR)
})
