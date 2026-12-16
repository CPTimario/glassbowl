/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    // Process CSS, so tests that read stylesheets (``?raw``) see their text, not an empty file.
    css: true,
  },
})
