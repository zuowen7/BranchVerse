import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/health': 'http://127.0.0.1:8000',
    },
  },
  // `css: true` so a test can read a stylesheet's real text. Without it Vitest stubs CSS
  // imports and src/architecture.test.ts would inspect an empty string, passing a
  // scoping guard over nothing. No test imports main.ts, so this costs almost nothing.
  test: { environment: 'jsdom', include: ['src/**/*.test.ts'], restoreMocks: true, css: true },
})
