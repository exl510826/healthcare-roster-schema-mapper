import { expect, test } from '@playwright/test';

test('local SQL-backed foundation works in a real browser', async ({ page, request }, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  for (const name of ['Process a File', 'File Lifecycle', 'Standard Columns', 'Header History', 'Past Mappings', 'Tier 3 Review']) {
    await expect(page.getByRole('link', { name, exact: true })).toBeVisible();
  }
  await expect(page).toHaveTitle('Process a File | Mapper Agent');
  await expect(page.getByText('Database connected', { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('workspace.png'), fullPage: true });
  await page.getByRole('link', { name: 'Standard Columns', exact: true }).click();
  const schemas = await (await request.get('/api/output-schemas')).json();
  const query = new URLSearchParams({ active: 'all' });
  if (schemas[0]) query.set('output_schema_id', schemas[0].output_schema_id);
  const catalogue = await (await request.get(`/api/canonical-columns?${query}`)).json();
  await expect(page.getByText(`${catalogue.filter((row: { active: boolean }) => row.active).length} active columns`)).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('canonical-columns.png'), fullPage: true });
  const health = await request.get('/api/health');
  expect(health.status()).toBe(200);
  expect(await health.json()).toMatchObject({ status: 'ok', database: 'connected' });
  await page.getByRole('link', { name: 'Tier 3 Review', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Tier 3 Review', exact: true })).toBeVisible();
  await expect(page.getByRole('group', { name: 'Staging review filters' })).toBeVisible();
  await expect(page.getByRole('searchbox')).toHaveCount(0);
  await page.getByRole('link', { name: 'Past Mappings', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Past Mappings', exact: true })).toBeVisible();
  expect(errors).toEqual([]);

  // Exercise a visible failure without changing the configured database.
  await page.route('**/api/canonical-columns?**', route => route.fulfill({ status: 503, json: {} }));
  await page.getByRole('link', { name: 'Standard Columns', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('database is unavailable');
  await page.screenshot({ path: testInfo.outputPath('api-error.png'), fullPage: true });
  await page.unroute('**/api/canonical-columns?**');
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByRole('heading', { name: 'Column definitions', exact: true })).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('link', { name: 'Process a File', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Process a File', exact: true })).toBeVisible();
  await expect(page.getByLabel('Roster file')).toBeEnabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: testInfo.outputPath('mobile-workspace.png'), fullPage: true });
});
