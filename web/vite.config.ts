/// <reference types="vitest/config" />
import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const API_PROXY = 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
  server: {
    proxy: {
      // SPA routes stay on Vite. Only /api is the gateway, with the prefix stripped.
      // timeout 0 covers SSE on /api/ask and /api/sessions/.../ask.
      '/api': {
        target: API_PROXY,
        changeOrigin: true,
        timeout: 0,
        proxyTimeout: 0,
        rewrite: (requestPath) => requestPath.replace(/^\/api/, '') || '/',
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/features/guest/vitest.setup.ts'],
    include: [
      'src/features/guest/**/*.{test,spec}.{ts,tsx}',
      'src/features/broker/**/*.test.tsx',
      'src/features/auth/**/*.test.ts',
      'src/features/auth/**/*.test.tsx',
      'src/features/admin/**/*.test.tsx',
      'src/features/investor/**/*.{test,spec}.{ts,tsx}',
    ],
    fileParallelism: false,
  },
})