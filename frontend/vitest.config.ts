import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'node',
    // Tests read App.css?raw to check motion and tab rules.
    css: true,
    include: ['src/**/*.test.ts'],
  },
})
