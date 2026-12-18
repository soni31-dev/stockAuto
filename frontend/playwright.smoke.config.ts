import { defineConfig } from '@playwright/test'

// Local only: the built dashboard + the real API on a throwaway test database
// with FYERS mocked (tests/e2e_server.py). Unlike playwright.config.ts, this
// never talks to production.
//
//   TEST_DATABASE_URL=postgresql://user@127.0.0.1:5432/x_test E2E_PYTHON=/path/to/python \
//     npm run test:smoke
const API = 'http://127.0.0.1:8123'
const WEB = 'http://127.0.0.1:4173'

export default defineConfig({
  testDir: './e2e-smoke',
  timeout: 30_000,
  workers: 1, // the tests share one database
  forbidOnly: true,
  reporter: 'list',
  use: {
    baseURL: WEB,
    browserName: 'chromium',
    viewport: { width: 1440, height: 1000 },
    screenshot: 'only-on-failure',
  },
  webServer: [
    {
      command: `${process.env.E2E_PYTHON ?? 'python3'} -m tests.e2e_server`,
      cwd: '..',
      url: `${API}/health`,
      reuseExistingServer: false,
    },
    {
      command: 'npm run build && npx vite preview --host 127.0.0.1 --port 4173 --strictPort',
      url: WEB,
      env: { API_TARGET: API },
      timeout: 120_000,
      reuseExistingServer: false,
    },
  ],
})
