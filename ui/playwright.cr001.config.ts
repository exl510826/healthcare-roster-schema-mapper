import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e', testMatch: process.env.CR001_LEGACY === '1' ? ['**/ingestion.spec.ts', '**/mapping.spec.ts', '**/history.spec.ts'] : '**/cr001.spec.ts',
  fullyParallel: false, workers: 1, timeout: 60000,
  expect: { timeout: 15000 },
  outputDir: process.env.CR001_LEGACY === '1' ? '../.local/cr001-tests/legacy-results' : '../.local/cr001-tests/browser-results',
  reporter: [['list'], ['json', { outputFile: process.env.CR001_LEGACY === '1' ? '../.local/cr001-tests/legacy-browser.json' : '../.local/cr001-tests/browser.json' }]],
  use: { baseURL: 'http://127.0.0.1:5181', trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 1000 } } }],
  webServer: {
    command: 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ../scripts/start-cr001-tests.ps1',
    url: 'http://127.0.0.1:5181', reuseExistingServer: false, timeout: 60000,
  },
});
