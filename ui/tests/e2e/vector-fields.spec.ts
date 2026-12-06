import { expect, test } from '@playwright/test';
import type { APIRequestContext } from '@playwright/test';
import { randomUUID } from 'node:crypto';

const schema = 'MEDICAID_PROVIDER_DEMOGRAPHICS_V2';
async function create(request: APIRequestContext, headers: string[]) {
  expect((await request.get('/api/health')).headers()['x-mapper-test-database']).toBe('agent_parser_cr001_test');
  const response = await request.post('/api/files', { multipart: {
    output_schema_id: schema, file: { name: `MEDICAID_TX_${randomUUID().slice(0, 8)}_VectorBrowser_20261020T110000.csv`, mimeType: 'text/csv',
      buffer: Buffer.from(headers.join(',') + '\n' + headers.map(() => 'Synthetic').join(',') + '\n') },
  } });
  expect(response.status()).toBe(201);
  const file = await response.json(); const sheet = file.sheets[0].source_sheet_id;
  const root = `/api/files/${file.source_file_id}/sheets/${sheet}`;
  expect((await request.post(root + '/extract', { data: { header_row: 0, expected_revision: 0 } })).status()).toBe(200);
  const card = await (await request.get(root + '/workflow')).json();
  expect((await request.post(root + '/workflow/confirm', { data: { expected_revision: 1, state_version: card.state_version, header_row: 0 } })).status()).toBe(200);
  return { root, route: `/#history?view=mapping&file=${file.source_file_id}&sheet=${sheet}&revision=1` };
}

test('named and numbered vectors, manual selection, approval and concrete exports', async ({ page, request }) => {
  const item = await create(request, ['Primary Specialty', 'Secondary Specialty', 'Addl Specialty', 'Language 1', 'Language 2', 'Language42']);
  await page.goto(item.route);
  await expect(page.getByRole('heading', { name: 'Map Columns', exact: true })).toBeVisible();
  await expect(page.getByText(/Mapping run (queued|running):/)).toBeHidden();
  for (const [letter, name] of [['A', 'Specialty_1'], ['B', 'Specialty_2'], ['C', 'Specialty_3'], ['D', 'Provider_language_1'], ['E', 'Provider_language_2'], ['F', 'Provider_language_42']]) {
    await expect(page.getByRole('combobox', { name: `LOB ${letter}`, exact: true }).locator('option:checked')).toHaveText(name);
  }
  await page.getByRole('combobox', { name: 'Standard column B', exact: true }).selectOption('NO_VALID_MAPPING');
  await page.getByRole('combobox', { name: 'Standard column B', exact: true }).selectOption('medicaid.v2.provider_specialty');
  await expect(page.getByRole('combobox', { name: 'LOB B', exact: true }).locator('option:checked')).toHaveText('Specialty_2');
  await page.getByRole('button', { name: 'Save Draft', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Approve File Mapping', exact: true })).toBeEnabled();
  await page.screenshot({ path: '../.local/vector-fields/mapping-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1)).toBeTruthy();
  await page.screenshot({ path: '../.local/vector-fields/mapping-mobile.png', fullPage: true });
  page.once('dialog', d => d.accept());
  await page.getByRole('button', { name: 'Approve File Mapping', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Mapping JSON', exact: true })).toBeVisible();
  const link = await page.getByRole('link', { name: 'Mapping JSON', exact: true }).getAttribute('href');
  const exported = await (await request.get(link!)).json();
  expect(exported.decisions.map((d: { lob_target_name: string }) => d.lob_target_name)).toEqual(['Specialty_1', 'Specialty_2', 'Specialty_3', 'Provider_language_1', 'Provider_language_2', 'Provider_language_42']);
  await page.goto('/#canonical');
  await expect(page.getByRole('heading', { name: 'Standard Columns', exact: true })).toBeVisible();
  await expect(page.getByText('Vector · Specialty_*', { exact: true })).toBeVisible();
  await expect(page.getByText('Vector · Provider_language_*', { exact: true })).toBeVisible();
});

test('ambiguous occurrence can be entered and duplicate slots block approval with column highlights', async ({ page, request }) => {
  const item = await create(request, ['Language', 'Language 2']);
  await page.goto(item.route);
  await expect(page.getByText(/Mapping run (queued|running):/)).toBeHidden();
  const first = page.getByRole('spinbutton', { name: 'Vector occurrence A', exact: true });
  await expect(first).toBeVisible();
  await first.fill('12345'); await first.blur();
  await expect(page.getByRole('combobox', { name: 'LOB A', exact: true }).locator('option:checked')).toHaveText('Provider_language_12345');
  const second = page.getByRole('spinbutton', { name: 'Vector occurrence B', exact: true });
  await second.fill('12345'); await second.blur();
  await expect(page.getByRole('combobox', { name: 'LOB B', exact: true }).locator('option:checked')).toHaveText('Provider_language_12345');
  await page.getByRole('button', { name: 'Save Draft', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Approve File Mapping', exact: true })).toBeDisabled();
  await expect(page.getByLabel('Approval readiness')).toContainText('Two columns use the same vector target');
  await expect(page.locator('.approval-row-reasons')).toHaveCount(2);
  await first.fill('12346'); await first.blur();
  await expect(page.getByRole('combobox', { name: 'LOB A', exact: true }).locator('option:checked')).toHaveText('Provider_language_12346');
  await page.getByRole('button', { name: 'Save Draft', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Approve File Mapping', exact: true })).toBeEnabled();
});
