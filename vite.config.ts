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
      // Behaviour that ships is the behaviour being measured: tests, type declarations and the
      // entry point are excluded so the numbers describe what a reader actually runs.
      include: ['src/**/*.{ts,vue}'],
      exclude: ['src/**/*.test.ts', 'src/**/*.d.ts', 'src/main.ts', 'tests/**'],
      thresholds: {
        // A ratchet, not a target, and these are measured rather than guessed. The first run of
        // `npm run test:coverage` reported statements 69.04, branches 79.18, functions 68.3,
        // lines 69.04, so each floor sits just under its real value: it fails on a regression
        // instead of on the day it is added.
        //
        // A threshold that has never been run is worse than none, because the first thing a red
        // build teaches a team is to delete the check. Only ever move these up.
        statements: 65,
        branches: 75,
        functions: 65,
        lines: 65,
      },
    },
  },
})
