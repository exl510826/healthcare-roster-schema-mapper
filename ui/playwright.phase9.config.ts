import { defineConfig } from '@playwright/test';
import base from './playwright.config';

export default defineConfig({ ...base, testIgnore: [], testMatch: '**/phase9.spec.ts',
  webServer: { command: 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ../scripts/start-local.ps1 -BackendFactory phase9_browser:create_browser_app -BackendAppDir tests', url: 'http://127.0.0.1:5173', timeout: 90000, reuseExistingServer: false } });
