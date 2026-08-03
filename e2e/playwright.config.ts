import { defineConfig, devices } from '@playwright/test';

/**
 * Playwright E2E tests for a2ui-workflow-streams.
 *
 * These tests validate the full stack: React frontend ↔ FastAPI BFF ↔ Temporal ↔ ADK.
 *
 * Run with:
 *   cd e2e && npx playwright test
 *
 * Run headed (to watch):
 *   cd e2e && npx playwright test --headed
 *
 * Prerequisites:
 *   The demo must be running: ./scripts/run-demo.sh
 *   Or use the webServer config below to auto-start it.
 */
export default defineConfig({
  testDir: './tests',
  fullyParallel: false,   // Run serially — tests share Temporal state
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1,             // Single worker — one Temporal server
  reporter: [
    ['html', { open: 'never' }],
    ['list'],
  ],
  timeout: 90_000,        // 90s — LLM calls are slow

  use: {
    baseURL: 'http://localhost:5173',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },

  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],

  // Uncomment to auto-start the demo. Requires nix + Temporal.
  // webServer: {
  //   command: './scripts/run-demo.sh',
  //   url: 'http://localhost:8000/health',
  //   reuseExistingServer: !process.env.CI,
  //   timeout: 60_000,
  // },
});
