import { expect, test } from '@playwright/test';
import type { APIRequestContext, Page } from '@playwright/test';
import path from 'node:path';
import { readFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';

const schema = 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1';
const multi = path.resolve('../backend/tests/fixtures/cr002-workflow.xlsx');
async function create(request: APIRequestContext, count = 3) {
  const token = randomUUID().slice(0, 8);
  const name = `MEDICAID_TX_${token}_CR002Browser_20261018T140000.csv`;
  const headers = Array.from({ length: count }, (_, i) => `${token} ${i === 0 ? 'NPI' : `Vendor Note ${i}`}`);
  const response = await request.post('/api/files', { multipart: { output_schema_id: schema,
    file: { name, mimeType: 'text/csv', buffer: Buffer.from(headers.join(',') + '\n0123456789,' + Array(count - 1).fill('Synthetic').join(',') + '\n') } } });
  expect(response.status()).toBe(201);
  const file = await response.json();
  const sheet = file.sheets[0].source_sheet_id;
  return { file, sheet, root: `/api/files/${file.source_file_id}/sheets/${sheet}` };
}
async function saved(request: APIRequestContext, root: string, revision = 0) {
  expect((await request.post(root + '/extract', { data: { header_row: 0, expected_revision: revision, confirm_reextraction: true } })).status()).toBe(200);
  const c = await (await request.get(root + '/workflow')).json();
  const response = await request.post(root + '/workflow/confirm', { data: { expected_revision: c.revision, state_version: c.state_version, header_row: 0 } });
  expect(response.status()).toBe(200);
}
const hash = (file: string, sheet: string, revision = 1, run = '') => `/#workspace?view=mapping&file=${file}&sheet=${sheet}&revision=${revision}${run ? `&run=${run}` : ''}`;
async function finished(page: Page) {
  await expect(page.getByRole('heading', { name: 'Map Columns', exact: true })).toBeVisible();
  await expect(page.locator('.mapping-table')).toBeVisible();
  await expect(page.getByText('Loading confirmed sheet…')).toBeHidden();
  await expect(page.getByText(/Mapping run (queued|running):/)).toBeHidden();
}
async function manualReview(page: Page, count = 3) {
  for (let i = 0; i < count; i++) {
    const letter = String.fromCharCode(65 + i);
    await page.getByRole('combobox', { name: `Standard column ${letter}`, exact: true }).selectOption(i === 0 ? 'medicaid.v1.provider_npi' : 'NO_VALID_MAPPING');
  }
  await page.getByRole('button', { name: 'Save Draft', exact: true }).click();
  await expect(page.getByText('Draft saved. No approval has been recorded.')).toBeVisible();
}
async function approve(page: Page) {
  await expect(page.getByRole('button', { name: 'Approve File Mapping' })).toBeEnabled();
  page.once('dialog', d => d.accept());
  await page.getByRole('button', { name: 'Approve File Mapping' }).click();
  await expect(page.getByText('Entire sheet approved. Its saved snapshot and exports are immutable.')).toBeVisible();
}
test.beforeAll(async ({ request }) => {
  const health = await request.get('/api/health');
  expect(health.headers()['x-mapper-test-database']).toBe('agent_parser_cr001_test');
  expect((await request.post('/api/semantic/rebuild')).ok()).toBeTruthy();
});

test('J1: discover every sheet, extract a five-slot draft and explicitly Save Header', async ({ page, request }) => {
  await page.goto('/#workspace');
  await page.getByRole('combobox', { name: 'Output format', exact: true }).selectOption(schema);
  await page.getByLabel('Keep standard workbooks together').check();
  await page.getByLabel('Review all headers before starting mapping').check();
  await page.getByLabel('Roster file', { exact: true }).setInputFiles({ name: `CR002_${randomUUID()}.xlsx`, mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: readFileSync(multi) });
  await expect(page.getByRole('link', { name: 'Review uploaded headers' })).toBeVisible();
  await page.getByRole('link', { name: 'Review Headers', exact: true }).click();
  const card = page.getByRole('article', { name: 'Sheet Provider_Demographics' }).first();
  await expect(card.getByText('Manual Mapping', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('article', { name: 'Sheet Unusual Ω' }).first()).toBeVisible();
  await page.screenshot({ path: '../.local/cr002-tests/A-sheet-dashboard.png', fullPage: true });
  await card.getByRole('link', { name: 'Review Sheet Headers', exact: true }).click();
  await expect(page.locator('.suggested-preview-row')).toContainText('SUGGESTED');
  await page.screenshot({ path: '../.local/cr002-tests/B-suggested-row.png', fullPage: true });
  await page.getByRole('button', { name: 'Select row 1', exact: true }).click();
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Save Header', exact: true })).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Manual Mapping', exact: true })).toHaveCount(0);
  const viewport = page.getByRole('region', { name: 'Scrollable extracted headers' });
  const dimensions = await viewport.evaluate(el => ({ height: el.clientHeight, full: el.scrollHeight, slot: el.querySelector('.extracted-header-slot')!.getBoundingClientRect().height }));
  expect(dimensions.full).toBeGreaterThan(dimensions.height);
  expect(dimensions.height).toBeLessThanOrEqual(dimensions.slot * 5 + 2);
  await viewport.focus(); await page.keyboard.press('End');
  await expect(viewport.getByText('CR002 Other Metadata', { exact: true })).toBeVisible();
  await page.screenshot({ path: '../.local/cr002-tests/C-draft-header-preview.png', fullPage: true });
  await page.getByRole('button', { name: 'Save Header', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Go to Mapping', exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Header History', exact: true }).click();
  await expect(card.getByRole('link', { name: 'View Saved Headers', exact: true })).toBeVisible();
  await page.reload();
  await page.getByRole('link', { name: 'Header History', exact: true }).click();
  await expect(card).toContainText('Headers saved');
  expect((await request.get('/api/cr001/evidence')).ok()).toBeTruthy();
});

test('J2: rejection before extraction affects only its sheet; history can reopen it', async ({ page, request }) => {
  const data = await create(request);
  await page.goto(`/#workspace?view=headers&file=${data.file.source_file_id}&sheet=${data.sheet}`);
  await expect(page.getByRole('button', { name: 'Reject Sheet', exact: true })).toBeEnabled();
  page.once('dialog', d => d.accept('Wrong sheet for this workflow'));
  await page.getByRole('button', { name: 'Reject Sheet', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Header History', exact: true })).toBeVisible();
  const rejected = page.getByRole('article').filter({ has: page.getByRole('heading', { name: data.file.original_filename, exact: true }) });
  await expect(rejected).toContainText('Sheet rejected');
  await page.screenshot({ path: '../.local/cr002-tests/E-header-history.png', fullPage: true });
  await rejected.getByRole('link', { name: 'View Rejected Sheet' }).click();
  page.once('dialog', d => d.accept('Rechecked and suitable'));
  await page.getByRole('button', { name: 'Reopen Sheet' }).click();
  await expect(page.getByRole('button', { name: 'Reject Sheet' })).toBeEnabled();
});

test('J3: bulk job, editable eight-column grid, whole-sheet approval and phase exports', async ({ page, request }) => {
  const data = await create(request);
  await saved(request, data.root);
  const before = await (await request.get('/api/cr001/evidence')).json();
  await page.goto(hash(data.file.source_file_id, data.sheet));
  await finished(page);
  await expect(page.locator('.mapping-table thead th')).toHaveText(['Select', 'Raw Col', 'Standard Column', 'Top-K Candidates', 'LOB Target', 'Tier Used', 'Reasoning', 'Status']);
  expect(await page.getByRole('row', { name: /^Mapping column / }).count()).toBe(3);
  expect(await page.getByRole('button', { name: /^Approve [A-Z]$/ }).count()).toBe(0);
  const run = new URLSearchParams(page.url().split('?')[1]).get('run')!;
  const result = await (await request.get(`/api/sheet-runs/${run}`)).json();
  expect(result.metrics.processed).toBe(3);
  const after = await (await request.get('/api/cr001/evidence')).json();
  expect(after.models.qwen).toBeGreaterThan(before.models.qwen);
  expect(after.models.jev).toBe(0);
  await page.screenshot({ path: '../.local/cr002-tests/D-bulk-review.png', fullPage: true });
  await manualReview(page);
  await approve(page);
  await expect(page.getByRole('link', { name: 'Mapping Excel', exact: true })).toBeVisible();
  expect((await request.get(`/api/sheet-runs/${run}/export?format=xlsx`)).ok()).toBeTruthy();
  expect((await request.get(`/api/sheet-runs/${run}/export?format=json`)).ok()).toBeTruthy();
  await page.getByRole('link', { name: 'Past Mappings', exact: true }).click();
  const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: data.file.original_filename, exact: true }) });
  await expect(card).toContainText('Mapping Approved');
  await card.getByRole('button', { name: 'Metrics', exact: true }).click();
  await page.screenshot({ path: '../.local/cr002-tests/F-mapping-history.png', fullPage: true });
});

test('J4: approved history edit creates M2 and leaves M1 export unchanged', async ({ page, request }) => {
  const data = await create(request);
  await saved(request, data.root);
  await page.goto(hash(data.file.source_file_id, data.sheet)); await finished(page); await manualReview(page); await approve(page);
  const run1 = new URLSearchParams(page.url().split('?')[1]).get('run')!;
  const original = await (await request.get(`/api/sheet-runs/${run1}/export`)).json();
  page.once('dialog', d => d.accept());
  await page.getByRole('button', { name: 'Edit Mapping', exact: true }).click();
  await expect(page.getByText(/H1 \/ M2/)).toBeVisible();
  await page.getByRole('combobox', { name: 'Standard column A', exact: true }).selectOption('NO_VALID_MAPPING');
  await page.getByRole('button', { name: 'Save Draft', exact: true }).click(); await approve(page);
  expect(await (await request.get(`/api/sheet-runs/${run1}/export`)).json()).toEqual(original);
  await page.screenshot({ path: '../.local/cr002-tests/G-approved-metrics.png', fullPage: true });
});

test('J5: changed header revision locks stale mapping links but preserves approved history', async ({ page, request }) => {
  const data = await create(request);
  await saved(request, data.root);
  await page.goto(hash(data.file.source_file_id, data.sheet)); await finished(page); await manualReview(page); await approve(page);
  const run1 = new URLSearchParams(page.url().split('?')[1]).get('run')!;
  await saved(request, data.root, 1);
  await page.goto(hash(data.file.source_file_id, data.sheet));
  await expect(page.getByRole('alert')).toContainText('Save Header for this current sheet revision');
  await page.goto(hash(data.file.source_file_id, data.sheet, 1, run1));
  await expect(page.getByText(/older or unconfirmed header revision/)).toBeVisible();
  await expect(page.getByRole('link', { name: 'Mapping JSON', exact: true })).toBeVisible();
});

test('J6: reopening a run after refresh reuses its results and keeps unresolved review available', async ({ page, request }) => {
  const data = await create(request);
  await saved(request, data.root);
  await page.goto(hash(data.file.source_file_id, data.sheet)); await finished(page);
  const first = page.url(); const counters = (await (await request.get('/api/cr001/evidence')).json()).models;
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Process a File', exact: true })).toBeVisible();
  await page.goto(first); await finished(page);
  expect(page.url()).toBe(first);
  expect((await (await request.get('/api/cr001/evidence')).json()).models).toEqual(counters);
  const run = new URLSearchParams(first.split('?')[1]).get('run')!;
  expect((await request.get(`/api/sheet-runs/${run}/export`)).status()).toBe(409);
  await page.getByRole('combobox', { name: 'Standard column A', exact: true }).selectOption('NO_VALID_MAPPING');
  await expect(page.getByRole('button', { name: 'Save Draft', exact: true })).toBeEnabled();
});
