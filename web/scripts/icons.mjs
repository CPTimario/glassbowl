// Generates the favicon, app icons and link preview image from public/logo.svg: `pnpm icons`. Commit the output.
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { Resvg } from '@resvg/resvg-js'

const PUBLIC = new URL('../public/', import.meta.url)
const logo = readFileSync(new URL('logo.svg', PUBLIC), 'utf8')
const inner = logo.replace(/^[\s\S]*?<svg[^>]*>/, '').replace(/<\/svg>\s*$/, '').replace(/<title>.*?<\/title>/, '')

/** The symbol centred on a square tile; ``scale`` is the symbol's share of the tile. */
function tile(size, { background, scale, radius = 0 }) {
  const symbol = size * scale
  const offset = (size - symbol) / 2
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
  ${background ? `<rect width="${size}" height="${size}" rx="${radius}" fill="${background}"/>` : ''}
  <g fill="none" transform="translate(${offset} ${offset}) scale(${symbol / 32})">${inner}</g>
</svg>`
  return new Resvg(svg).render().asPng()
}

/** The link preview (Open Graph, 1200 × 630, #88): the symbol on a white tile, on the brand's
 * night blue with a teal glow. No text: previews show the page's title beside it, and resvg would
 * need a font file. */
function preview() {
  const [width, height, size] = [1200, 630, 280]
  const [x, y] = [(width - size) / 2, (height - size) / 2]
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
  <defs><radialGradient id="glow" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#0A6F6A"/><stop offset="1" stop-color="#0B1D2A"/></radialGradient></defs>
  <rect width="${width}" height="${height}" fill="#0B1D2A"/>
  <circle cx="${width / 2}" cy="${height / 2}" r="${height * 0.75}" fill="url(#glow)"/>
  <rect x="${x}" y="${y}" width="${size}" height="${size}" rx="${size * 0.21}" fill="#FFFFFF"/>
  <g fill="none" transform="translate(${x + size * 0.125} ${y + size * 0.125}) scale(${(size * 0.75) / 32})">${inner}</g>
</svg>`
  return new Resvg(svg).render().asPng()
}

const WHITE = '#FFFFFF'
const icons = {
  // iOS fills transparency with black and rounds the corners itself: a square, opaque tile.
  'apple-touch-icon.png': tile(180, { background: WHITE, scale: 0.72 }),
  'icon-192.png': tile(192, { background: WHITE, scale: 0.75, radius: 40 }),
  'icon-512.png': tile(512, { background: WHITE, scale: 0.75, radius: 108 }),
  // Maskable: the platform crops to a circle or squircle, so the symbol stays in the middle 60%.
  'icon-maskable-512.png': tile(512, { background: WHITE, scale: 0.6 }),
  // The emails' logo: 28 px high, at 2x (server/src/glassbowl_server/integrations/email_templates.py).
  'email/logo@2x.png': tile(56, { scale: 1 }),
  'og.png': preview(),
}
mkdirSync(new URL('email/', PUBLIC), { recursive: true })
for (const [name, png] of Object.entries(icons)) writeFileSync(new URL(name, PUBLIC), png)
copyFileSync(new URL('logo.svg', PUBLIC), new URL('favicon.svg', PUBLIC))
console.log(`wrote favicon.svg and ${Object.keys(icons).join(', ')}`)
