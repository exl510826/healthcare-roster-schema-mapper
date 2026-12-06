import { expect, test } from '@playwright/test';

test('a saved catalogue change locks navigation until the index is ready', async ({ page }) => {
  const column = { canonical_id: 'example.npi', canonical_name: 'PROVIDER_NPI', domain: 'Identifiers', data_type: 'string', description: 'Provider identifier', active: true };
  const version = { catalogue_version_id: 'catalogue-v1', version_number: 1, created_at: '2026-01-01T00:00:00', change_summary: 'Baseline' };
  let saves = 0;
  let rebuilds = 0;
  let releaseBuild: (result: { status: string; message?: string }) => void = () => {};

  await page.route('**/api/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    let data: unknown;
    if (path === '/api/health') data = { status: 'ok', database: 'connected' };
    else if (path === '/api/catalogue/version') data = version;
    else if (path === '/api/catalogue/versions') data = [version];
    else if (path === '/api/canonical-columns') data = [column];
    else if (path === '/api/canonical-columns/example.npi' && request.method() === 'PUT') {
      saves += 1;
      data = { version };
    } else if (path === '/api/semantic/rebuild' && request.method() === 'POST') {
      rebuilds += 1;
      data = await new Promise(resolve => { releaseBuild = resolve; });
    } else if (['/api/lob-targets', '/api/output-schemas', '/api/sheet-runs/auto-approvals'].includes(path)) data = [];
    else return route.abort();
    await route.fulfill({ json: data });
  });

  await page.goto('/#canonical');
  await page.getByRole('button', { name: 'Add Standard Column' }).click();
  const newColumn = page.getByRole('form', { name: 'Standard column editor' });
  await expect(newColumn.getByPlaceholder('example.provider_directory_reference', { exact: true })).toHaveValue('');
  await expect(newColumn.getByPlaceholder('DirectoryReference', { exact: true })).toHaveValue('');
  await newColumn.getByRole('button', { name: 'Cancel' }).click();
  expect(saves).toBe(0);
  expect(rebuilds).toBe(0);
  await page.getByRole('button', { name: 'Edit example.npi' }).click();
  const editor = page.getByRole('form', { name: 'Standard column editor' });
  await editor.getByRole('textbox', { name: 'Description', exact: true }).fill('National Provider Identifier');
  await editor.getByRole('textbox', { name: 'standard_target', exact: true }).fill('NPI');
  expect(rebuilds).toBe(0);
  await editor.getByRole('button', { name: 'Save Standard Column' }).click();
  const progress = page.getByRole('dialog', { name: 'Rebuilding the search index' });
  await expect(progress.getByRole('status')).toContainText('Your changes were saved');
  await expect.poll(() => rebuilds).toBe(1);
  expect(saves).toBe(1);
  await page.keyboard.press('Escape');
  await expect(progress).toBeVisible();
  await page.evaluate(() => { window.location.hash = '#workspace'; });
  await expect(page).toHaveURL(/#canonical$/);

  releaseBuild({ status: 'failed', message: 'Ollama is unavailable.' });
  const failure = page.getByRole('dialog', { name: 'Search index rebuild failed' });
  await expect(failure.getByRole('alert')).toHaveText('Ollama is unavailable.');
  await failure.getByRole('button', { name: 'Retry rebuild' }).click();
  await expect.poll(() => rebuilds).toBe(2);
  expect(saves).toBe(1);
  releaseBuild({ status: 'ready' });
  await expect(progress).toHaveCount(0);
  await page.getByRole('link', { name: 'Process a File', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Process a File', exact: true })).toBeVisible();
});
