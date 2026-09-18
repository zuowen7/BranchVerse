import js from '@eslint/js'
import prettier from 'eslint-config-prettier'
import pluginVue from 'eslint-plugin-vue'
import globals from 'globals'
import tseslint from 'typescript-eslint'

/**
 * One flat config for the whole frontend.
 *
 * ESLint owns correctness here (unused bindings, unsafe patterns, Vue template mistakes) and
 * Prettier owns formatting, which is why `eslint-config-prettier` comes last: it switches off
 * every rule that fights the formatter. Nothing that costs per-file type information is
 * enabled - `vue-tsc` already type-checks the project in `npm run build`.
 */
export default tseslint.config(
  { ignores: ['dist/**', 'coverage/**', 'node_modules/**', 'design/**', 'server/**'] },

  js.configs.recommended,
  ...tseslint.configs.recommended,
  ...pluginVue.configs['flat/recommended'],
  prettier,

  {
    files: ['**/*.{ts,vue}'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: { ...globals.browser, ...globals.node },
      // Vue single-file components hold TypeScript in <script setup>, so the Vue parser
      // delegates script contents to the TypeScript parser.
      parserOptions: { parser: tseslint.parser },
    },
    rules: {
      'vue/multi-word-component-names': 'off', // App.vue and CommunityApp.vue are entry points, not reusable components
      'vue/max-attributes-per-line': 'off', // the existing templates are deliberately airy
      'vue/singleline-html-element-content-newline': 'off',
      'vue/attributes-order': 'off',
      '@typescript-eslint/no-explicit-any': 'warn', // a cast is a decision, not an error
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_', varsIgnorePattern: '^_' }],
      'no-console': ['warn', { allow: ['warn', 'error'] }],
      eqeqeq: ['error', 'smart'],
      'prefer-const': 'error',
    },
  },

  {
    files: ['**/*.test.ts'],
    languageOptions: { globals: { ...globals.node } },
    rules: {
      '@typescript-eslint/no-explicit-any': 'off', // fakes deliberately mirror loose runtime shapes
      '@typescript-eslint/no-non-null-assertion': 'off',
    },
  },
)
