import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { expect, test } from '@playwright/test';

test('manual mapping saves, reviews, protects unsaved edits and exports persisted state', async ({ page, request }, testInfo) => {
  const upload = await request.post('/api/files', { multipart: { file: {
    name: 'phase3_browser_roster.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: await readFile(path.resolve('../backend/tests/fixtures/phase9_regression_mapping.xlsx')),
  } } });
  expect(upload.status()).toBe(201);
  const file = await upload.json();
  const sheet = file.sheets.find((value: { sheet_name: string }) => value.sheet_name === 'Roster');
  const scope = `/api/files/${file.source_file_id}/sheets/${sheet.source_sheet_id}`;
  expect((await request.post(`${scope}/extract`, { data: { header_row: 3 } })).status()).toBe(200);
  await page.goto('/#workspace');
  await page.getByRole('button', { name: 'Open stored roster', exact: true }).click();
  await page.getByLabel('Recent local uploads (up to 50)').selectOption(file.source_file_id);
  await page.getByRole('button', { name: 'Open roster', exact: true }).click();
  await expect(page.getByText('phase3_browser_roster.xlsx', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Manual mapping', exact: true }).click();
  const mapping = page.getByRole('region', { name: 'Manual mapping workspace', exact: true });
  const row = (letter: string) => mapping.getByRole('row', { name: `Mapping column ${letter}`, exact: true });
  await expect(row('A')).toBeVisible();
  const choose = async (letter: string, canonical: string) => {
    await row(letter).getByLabel(`Canonical ${letter}`, { exact: true }).selectOption(canonical);
    await row(letter).getByLabel(`LOB ${letter}`, { exact: true }).selectOption('synthetic.demographics');
  };
  await choose('A', 'synthetic.member_first_name');
  await choose('B', 'synthetic.member_last_name');
  await choose('C', 'synthetic.member_id');
  await row('D').getByLabel('Canonical D', { exact: true }).selectOption('NO_VALID_MAPPING');
  await expect(row('D').getByLabel('LOB D', { exact: true })).toBeDisabled();
  await expect(row('B').getByText('Address', { exact: true })).toBeVisible();
  await expect(row('C').getByText('Address', { exact: true })).toBeVisible();
  await expect(row('D').getByText('[Blank column D]')).toBeVisible();
  await Promise.all([page.waitForResponse(response => response.url().endsWith(`${scope}/mapping`) && response.request().method() === 'PUT'), mapping.getByRole('button', { name: 'Save mappings', exact: true }).click()]);
  await expect(mapping.getByText('Saved mappings. Edited reviewed mappings are returned to Draft.')).toBeVisible();
  await expect(row('A').getByLabel('Select mapping A')).toBeDisabled();
  await expect(mapping.getByRole('button', { name: 'Approve selected', exact: true })).toBeDisabled();
  for (const letter of ['A', 'B']) {
    await expect(row(letter).getByRole('button', { name: `Approve ${letter}`, exact: true })).toBeEnabled();
    await row(letter).getByRole('button', { name: `Approve ${letter}`, exact: true }).click();
  }
  await expect(row('E').getByRole('button', { name: 'Approve E', exact: true })).toBeDisabled();
  await Promise.all([page.waitForResponse(response => response.url().endsWith(`${scope}/mapping`) && response.request().method() === 'PUT'), mapping.getByRole('button', { name: 'Save mappings', exact: true }).click()]);
  await expect(mapping.getByText('Saved mappings. Edited reviewed mappings are returned to Draft.')).toBeVisible();
  await expect(row('A').getByText('Approved', { exact: true })).toBeVisible();
  await expect(row('B').getByText('Approved', { exact: true })).toBeVisible();
  await row('B').getByRole('button', { name: 'Reject B', exact: true }).click();
  await Promise.all([page.waitForResponse(response => response.url().endsWith(`${scope}/mapping`) && response.request().method() === 'PUT'), mapping.getByRole('button', { name: 'Save mappings', exact: true }).click()]);
  await expect(row('B').getByText('Rejected', { exact: true })).toBeVisible();
  await expect(mapping.getByRole('button', { name: 'Save mappings', exact: true })).toBeDisabled();
  await page.reload();
  await page.getByRole('button', { name: 'Manual mapping', exact: true }).click();
  await expect(row('A').getByText('Approved', { exact: true })).toBeVisible();
  await expect(row('B').getByText('Rejected', { exact: true })).toBeVisible();
  await expect(row('D').getByText('No Mapping', { exact: true })).toBeVisible();
  await row('A').getByRole('button', { name: 'Details A', exact: true }).click();
  await expect(mapping.getByRole('region', { name: 'Mapping details' }).getByText('Synthetic Person 0', { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 1920, height: 1080 });
  await mapping.screenshot({ path: testInfo.outputPath('manual-mapping.png'), animations: 'disabled' });
  await page.setViewportSize({ width: 1440, height: 1000 });

  await row('A').getByLabel('Canonical A', { exact: true }).selectOption('synthetic.member_last_name');
  await expect(row('A').getByText('Draft', { exact: true })).toBeVisible();
  const cancelNext = () => page.once('dialog', dialog => dialog.dismiss());
  cancelNext();
  await page.getByRole('link', { name: 'Canonical Columns', exact: true }).click();
  await expect(row('A').getByLabel('Canonical A', { exact: true })).toHaveValue('synthetic.member_last_name');
  cancelNext();
  await page.getByLabel('Worksheet').selectOption({ label: 'Overview' });
  await expect(page.getByLabel('Worksheet')).toHaveValue(sheet.source_sheet_id);
  cancelNext();
  await page.getByLabel('Roster file', { exact: true }).setInputFiles(path.resolve('../backend/tests/fixtures/simple.csv'));
  await expect(page.getByText('phase3_browser_roster.xlsx', { exact: true })).toBeVisible();
  await mapping.getByLabel('Search raw header').fill('Address');
  await expect(row('B')).toBeVisible();
  await mapping.getByLabel('Search raw header').clear();
  await expect(row('A').getByLabel('Canonical A', { exact: true })).toHaveValue('synthetic.member_last_name');
  for (const format of ['csv', 'json'] as const) {
    const downloadPromise = page.waitForEvent('download');
    await mapping.getByRole('button', { name: `Export ${format.toUpperCase()}`, exact: true }).click();
    const download = await downloadPromise;
    const content = await readFile((await download.path())!, 'utf8');
    if (format === 'json') {
      const exported = JSON.parse(content);
      expect(exported).toHaveLength(4);
      expect(exported[0].status).toBe('approved');
      expect(exported[0].standardized_col_id).toBe('synthetic.member_first_name');
      expect(exported[1].status).toBe('rejected');
      expect(exported[1].standardized_col_id).not.toBe(exported[2].standardized_col_id);
      expect(exported[3].standardized_col_name).toBe('NO_VALID_MAPPING');
      expect(exported[3].lob_target_id).toBeNull();
      expect(exported.every((value: { confidence: unknown }) => value.confidence === null)).toBe(true);
    } else {
      expect(content).toContain('"raw_col"');
      expect(content).toContain('"NO_VALID_MAPPING"');
      expect(content).toContain('"MEMBER_FIRST_NAME"');
    }
  }
  await page.route(`**${scope}/mapping`, async route => {
    if (route.request().method() === 'PUT') await route.fulfill({ status: 503, json: { detail: 'Synthetic save failure. Retry the save.' } });
    else await route.continue();
  });
  await Promise.all([page.waitForResponse(response => response.url().endsWith(`${scope}/mapping`) && response.request().method() === 'PUT'), mapping.getByRole('button', { name: 'Save mappings', exact: true }).click()]);
  await expect(mapping.getByRole('alert')).toContainText('Synthetic save failure');
  await expect(row('A').getByLabel('Canonical A', { exact: true })).toHaveValue('synthetic.member_last_name');
  await expect(mapping.getByText('1 unsaved row(s)')).toBeVisible();
  await page.unroute(`**${scope}/mapping`);
  await Promise.all([page.waitForResponse(response => response.url().endsWith(`${scope}/mapping`) && response.request().method() === 'PUT'), mapping.getByRole('button', { name: 'Save mappings', exact: true }).click()]);
  await expect(mapping.getByRole('button', { name: 'Save mappings', exact: true })).toBeDisabled();
  await expect(row('A').getByText('Draft', { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await mapping.screenshot({ path: testInfo.outputPath('mobile-mapping.png'), animations: 'disabled' });
  await page.getByRole('button', { name: 'Inspect source', exact: true }).click();
  cancelNext();
  await page.getByRole('button', { name: 'Re-extract headers', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Re-extraction preserves saved mappings');
  expect((await (await request.get(`${scope}/mapping`)).json()).decisions).toHaveLength(4);
});
