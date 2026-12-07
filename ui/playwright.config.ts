import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e', fullyParallel: false, workers: 1,
  testIgnore: ['**/cr001.spec.ts', '**/phase8.spec.ts', '**/phase9.spec.ts', '**/phase10.spec.ts', '**/file-splitter.spec.ts'],
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: 'http://127.0.0.1:5173', trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 1000 } } }],
  webServer: {
    command: 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ../scripts/start-local.ps1',
    url: 'http://127.0.0.1:5173', timeout: 60000,
    reuseExistingServer: process.env.PLAYWRIGHT_REUSE_SERVER === '1',
  },
});
