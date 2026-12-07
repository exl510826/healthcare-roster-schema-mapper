import { defineConfig, devices } from '@playwright/test';
import isolated from './playwright.header.config';

export default defineConfig({
  ...isolated,
  testMatch: '**/file-splitter.spec.ts',
  outputDir: '../.local/file-splitter/browser-results',
  reporter: [['list']],
  webServer: {
    command: 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ../scripts/start-vector-tests.ps1',
    url: 'http://127.0.0.1:5181', reuseExistingServer: false, timeout: 60000,
    env: {
      ROSTER_COMPLEXITY_CONFIG: 'tests/fixtures/split-pipeline/complexity.json',
      ROSTER_COMPLEXITY_SCRIPTS_DIR: 'tests/fixtures/split-pipeline',
    },
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], channel: process.env.PLAYWRIGHT_CHANNEL } }],
});
