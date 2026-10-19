import { expect, test } from '@playwright/test';

test('local SQL-backed foundation works in a real browser', async ({ page, request }, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  for (const name of ['Mapping Workspace', 'Canonical Columns', 'Mapping History', 'Settings']) {
    await expect(page.getByRole('link', { name, exact: true })).toBeVisible();
  }
  await expect(page.getByText('Database connected', { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('workspace.png'), fullPage: true });
  await page.getByRole('link', { name: 'Canonical Columns', exact: true }).click();
  await expect(page.getByText('MEMBER_ID', { exact: true })).toBeVisible();
  await expect(page.getByText('MEMBER_DATE_OF_BIRTH', { exact: true })).toBeVisible();
  const catalogue = await (await request.get('/api/canonical-columns?active=all')).json();
  await expect(page.getByText(`${catalogue.filter((row: { active: boolean }) => row.active).length} active columns`)).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('canonical-columns.png'), fullPage: true });
  const health = await request.get('/api/health');
  expect(health.status()).toBe(200);
  expect(await health.json()).toMatchObject({ status: 'ok', database: 'connected' });
  await page.getByRole('link', { name: 'Settings', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible();
  await expect(page.getByRole('listitem').getByText('Demographics', { exact: true })).toBeVisible();
  await expect(page.getByRole('listitem').filter({ has: page.getByText('Demographics', { exact: true }) }).getByText(/Entity: Unspecified/)).toBeVisible();
  await page.getByRole('link', { name: 'Mapping History', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Mapping history records' })).toBeVisible();
  expect(errors).toEqual([]);

  // Exercise a visible failure without changing the configured database.
  await page.route('**/api/canonical-columns?**', route => route.fulfill({ status: 503, json: {} }));
  await page.getByRole('link', { name: 'Canonical Columns', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('database is unavailable');
  await page.screenshot({ path: testInfo.outputPath('api-error.png'), fullPage: true });
  await page.unroute('**/api/canonical-columns?**');
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByText('MEMBER_ID', { exact: true })).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('link', { name: 'Mapping Workspace', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Uploaded Files', exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath('mobile-workspace.png'), fullPage: true });
});
