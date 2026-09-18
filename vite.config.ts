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
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.ts'],
    restoreMocks: true,
    css: true,
    coverage: {
      provider: 'v8',
      reporter: ['text', 'json-summary', 'html'],
      reportsDirectory: './coverage',
      // Behaviour that ships is the behaviour being measured: types, mocks and the Sample
      // app are excluded so the numbers describe what a reader actually runs.
      include: ['src/**/*.{ts,vue}'],
      exclude: ['src/**/*.test.ts', 'src/**/*.d.ts', 'src/main.ts', 'tests/**'],
      thresholds: {
        // A ratchet, not a target. These start low on purpose: the first CI run prints the
        // real numbers, and that measurement - not a guess - is what they should be raised
        // to, one PR at a time. Only ever move them up.
        statements: 50,
        branches: 40,
        functions: 50,
        lines: 50,
      },
    },
  },
})
