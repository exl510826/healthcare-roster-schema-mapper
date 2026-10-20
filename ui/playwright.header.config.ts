import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e', testMatch: '**/header-detection.spec.ts',
  fullyParallel: false, workers: 1, timeout: 60000,
  expect: { timeout: 15000 },
  outputDir: '../.local/header-detection/browser-results',
  reporter: [['list'], ['json', { outputFile: '../.local/header-detection/browser.json' }]],
  use: { baseURL: 'http://127.0.0.1:5181', trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 1000 } } }],
  // Reuse the guarded launcher, which pins SQL to the test database and forbids paid calls.
  webServer: {
    command: 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ../scripts/start-vector-tests.ps1',
    url: 'http://127.0.0.1:5181', reuseExistingServer: false, timeout: 60000,
  },
});
