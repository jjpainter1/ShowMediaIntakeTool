import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import tseslint from 'typescript-eslint'
import { defineConfig, globalIgnores } from 'eslint/config'

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      globals: globals.browser,
    },
  },
  // Isolation rule: src/test-patterns/ must stay self-contained (no outside or package imports).
  {
    files: ['src/test-patterns/*.{ts,tsx}'],
    ignores: ['src/test-patterns/**/*.test.ts'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              regex: '^(?!\\./).*',
              message:
                'src/test-patterns/ must be self-contained with no external or outside-folder imports.',
            },
          ],
        },
      ],
    },
  },
  {
    files: ['src/test-patterns/*/*.{ts,tsx}'],
    ignores: ['src/test-patterns/**/*.test.ts'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              regex: '^(?!\\./|\\.\\./(?!\\.\\./)).*',
              message:
                'src/test-patterns/ must be self-contained with no external or outside-folder imports.',
            },
          ],
        },
      ],
    },
  },
])
