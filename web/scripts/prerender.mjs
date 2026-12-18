// Writes the pre-rendered public pages, sitemap.xml and llms.txt into dist (#88). Run by
// `pnpm build` after the client build and the SSR build of src/prerender.tsx; see that file.
import { readFileSync, rmSync, writeFileSync } from 'node:fs'

const DIST = new URL('../dist/', import.meta.url)
const SSR = new URL('../dist-ssr/', import.meta.url)

const { prerender } = await import(new URL('prerender.js', SSR).href)
const shell = readFileSync(new URL('index.html', DIST), 'utf8')
const files = prerender(shell)
for (const [name, text] of Object.entries(files)) writeFileSync(new URL(name, DIST), text)
// The SSR bundle is only for this step: nothing of it is deployed.
rmSync(SSR, { recursive: true, force: true })
console.log(`pre-rendered ${Object.keys(files).join(', ')}`)
