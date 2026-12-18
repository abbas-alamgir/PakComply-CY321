import { defineConfig, devices } from '@playwright/test';

// End-to-end tests against the real Django API and the Vite dev server.
// Run: npm run e2e   (the backend virtualenv must exist; see README)
export default defineConfig({
  testDir: './e2e',
  testMatch: '*.e2e.ts',
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  use: { baseURL: 'http://localhost:5173', trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    { command: 'node e2e/start-backend.mjs', url: 'http://127.0.0.1:8000/healthz', timeout: 240_000,
      reuseExistingServer: false },
    { command: 'npx vite --port 5173 --strictPort', url: 'http://localhost:5173', reuseExistingServer: false },
  ],
});
