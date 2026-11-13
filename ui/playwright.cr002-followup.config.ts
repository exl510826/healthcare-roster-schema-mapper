import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e', testMatch: ['**/cr002-followup.spec.ts', '**/hybrid-retrieval.spec.ts'],
  fullyParallel: false, workers: 1, timeout: 90000,
  expect: { timeout: 15000 },
  outputDir: '../.local/cr002-followup/browser-results',
  reporter: [['list'], ['json', { outputFile: '../.local/cr002-followup/browser.json' }]],
  use: { baseURL: 'http://127.0.0.1:5181', trace: 'retain-on-failure', screenshot: 'only-on-failure',
    launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH } },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 1000 } } }],
  webServer: {
    command: 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ../scripts/start-cr002-followup-tests.ps1',
    url: 'http://127.0.0.1:5181', reuseExistingServer: false, timeout: 60000,
  },
});
