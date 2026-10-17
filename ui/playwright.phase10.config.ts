import { defineConfig } from '@playwright/test';
import base from './playwright.config';

export default defineConfig({ ...base, testIgnore: [], testMatch: '**/phase10.spec.ts',
  timeout: 240000, expect: { timeout: 20000 },
  reporter: [['list'], ['json', { outputFile: '../reports/phase10-browser.json' }]],
  webServer: { command: 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ../scripts/start-local.ps1', url: 'http://127.0.0.1:5173', timeout: 60000, reuseExistingServer: true } });
