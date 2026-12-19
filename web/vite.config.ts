/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  build: {
    // Browsers with native light-dark(). Below these, the minifier rewrites it into
    // --lightningcss-light/dark toggles, which resolve where a token is declared (:root), not
    // where it's used, so .theme-dark, .theme-light and the projector would take the page's theme.
    cssTarget: ['chrome123', 'edge123', 'firefox120', 'safari17.5'],
  },
  test: {
    environment: 'jsdom',
    // Process CSS, so tests that read stylesheets (``?raw``) see their text, not an empty file.
    css: true,
  },
})
