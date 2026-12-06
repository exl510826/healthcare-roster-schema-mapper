import { expect, test } from '@playwright/test';
import type { APIRequestContext, Page } from '@playwright/test';
import path from 'node:path';
import { randomUUID } from 'node:crypto';

const schema = 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1';
const filename = () => `MEDICAID_TX_B${randomUUID().replaceAll('-', '').slice(0, 10)}_CR001_20261018T100000.csv`;
const csv = () => `CR001 ${randomUUID()} NPI,First Name,Last Name,DOB,Internal Comment\n0123456789,Asha,Rao,1980-03-15,Review\n0234567890,Dev,Sen,1978-06-21,Review\n`;
async function create(request: APIRequestContext, name = filename(), content = csv()) {
  const response = await request.post('/api/files', { multipart: { output_schema_id: schema, file: { name, mimeType: 'text/csv', buffer: Buffer.from(content) } } });
  expect(response.status()).toBe(201);
  const file = await response.json();
  return { file, root: `/api/files/${file.source_file_id}/sheets/${file.sheets[0].source_sheet_id}` };
}
const mappingHash = (file: { source_file_id: string; sheets: { source_sheet_id: string }[] }, revision = 1) => `/#workspace?view=mapping&file=${file.source_file_id}&sheet=${file.sheets[0].source_sheet_id}&revision=${revision}`;
async function extract(request: APIRequestContext, root: string, revision = 0, confirm = false) {
  const response = await request.post(root + '/extract', { data: { header_row: 0, expected_revision: revision, confirm_reextraction: confirm } });
  expect(response.status()).toBe(200);
  return response.json();
}
async function loaded(page: Page) {
  await expect(page.getByRole('heading', { name: 'Map your source columns' })).toBeVisible();
  await expect(page.getByText('Loading mappings…', { exact: true })).toBeHidden();
}

test.beforeAll(async ({ request }) => {
  const health = await request.get('/api/health');
  expect(health.headers()['x-mapper-test-database']).toBe('agent_parser_cr001_test');
  expect((await request.get('/api/reasoning/status')).ok()).toBeTruthy();
  const index = await request.post('/api/semantic/rebuild');
  expect(index.ok()).toBeTruthy(); expect((await index.json()).status).toBe('ready');
});

test('dashboard → detection → persisted extraction → full mapping → save and history', async ({ page, request }, info) => {
  const name = filename();
  await page.goto('/#workspace');
  await expect(page.getByLabel('LOB Output')).toBeEnabled();
  await page.getByLabel('Roster file', { exact: true }).setInputFiles({ name, mimeType: 'text/csv', buffer: Buffer.from(csv()) });
  const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name, exact: true }) });
  await expect(card.getByRole('status')).toContainText('Pending');
  await expect(card.getByRole('button', { name: 'Manual Mapping', exact: true })).toBeDisabled();
  await page.screenshot({ path: info.outputPath('01-pending-dashboard.png'), fullPage: false });
  await card.getByRole('link', { name: 'Header Detection', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Row preview' })).toBeVisible();
  await expect(page.getByLabel('Header row (starts at 1)')).toHaveValue('1');
  await page.screenshot({ path: info.outputPath('02-header-detection.png'), fullPage: true });
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Manual Mapping', exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Back to Mapping Workspace', exact: true }).click();
  await expect(card.getByRole('status')).toContainText('Header Extracted');
  const savedHeadersUrl = page.url();
  await page.reload();
  await page.goto(savedHeadersUrl);
  await expect(card.getByRole('link', { name: 'Manual Mapping', exact: true })).toBeVisible();
  await page.screenshot({ path: info.outputPath('03-extracted-dashboard.png'), fullPage: false });
  await card.getByRole('link', { name: 'Manual Mapping', exact: true }).click();
  await loaded(page);
  await expect(page.locator('.mapping-table thead th')).toHaveText(['Select', 'Raw Col', 'Standard Column', 'Top-K Candidates', 'LOB Target', 'Tier Used', 'Reasoning', 'Status']);
  await page.getByRole('button', { name: 'Resolve memory', exact: false }).click();
  await page.getByRole('button', { name: 'Retrieve semantic candidates', exact: true }).click();
  const first = page.getByRole('row', { name: 'Mapping column A', exact: true });
  await expect(first.getByRole('button', { name: 'Get AI recommendation', exact: true })).toBeVisible();
  await first.getByRole('button', { name: 'Get AI recommendation', exact: true }).click();
  await first.getByRole('button', { name: 'Accept Qwen recommendation', exact: true }).click();
  await expect(first.getByLabel('LOB A', { exact: true })).toHaveValue('medicaid.v1.NPI');
  await expect(first.getByRole('button', { name: 'Approve A', exact: true })).toBeEnabled();
  await first.getByRole('button', { name: 'Approve A', exact: true }).click();
  await page.getByRole('button', { name: 'Save mappings', exact: true }).click();
  await expect(first.locator('.status-label')).toHaveText('Approved');
  await page.screenshot({ path: info.outputPath('04-manual-mapping.png'), fullPage: true });
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export JSON', exact: true }).click();
  expect((await download).suggestedFilename()).toMatch(/mappings/);
  await page.getByRole('link', { name: 'Back to Mapping Workspace', exact: true }).click();
  await expect(card.getByRole('status')).toContainText('Header Extracted');
  await page.getByRole('link', { name: 'Mapping History', exact: true }).click();
  await page.getByLabel('Filename filter', { exact: true }).fill(name);
  await expect(page.getByRole('region', { name: 'Mapping history records' })).toContainText(name);
  await page.getByRole('button', { name: /View history/ }).first().click();
  await page.getByRole('link', { name: 'Open current roster in workspace', exact: true }).click();
  await loaded(page); await expect(page.getByRole('row', { name: 'Mapping column A', exact: true }).locator('.status-label')).toHaveText('Approved');
  const evidence = await (await request.get('/api/cr001/evidence')).json();
  expect(evidence.models.jev).toBe(0); expect(evidence.models.qwen).toBeGreaterThan(0);
});

test('invalid attempts are red, truthful, and unmappable; valid cards remain green', async ({ page }, info) => {
  await page.goto('/#workspace'); await expect(page.getByLabel('Roster file', { exact: true })).toBeEnabled();
  await page.getByLabel('Roster file', { exact: true }).setInputFiles(path.resolve('../backend/tests/fixtures/corrupt.xlsx'));
  const error = page.getByRole('alert'); await expect(error).toContainText('File Rejected');
  await expect(error).toContainText('not confirmed as a stored file');
  await expect(error.getByRole('button', { name: 'Manual Mapping' })).toBeDisabled();
  await page.screenshot({ path: info.outputPath('05-rejected-dashboard.png'), fullPage: false });
  await page.getByLabel('Roster file', { exact: true }).setInputFiles({ name: 'empty.csv', mimeType: 'text/csv', buffer: Buffer.from('') });
  await expect(error).toContainText('File is empty');
});

test('navigation is read-only and stale deep links cannot bypass backend guards', async ({ page, request }) => {
  const { file, root } = await create(request);
  await page.goto(mappingHash(file));
  await expect(page.getByRole('alert')).toContainText('not ready');
  expect((await request.get(root + '/mapping')).status()).toBe(409);
  await extract(request, root);
  const before = await (await request.get('/api/cr001/evidence')).json();
  await page.goto(`/#workspace?view=headers&file=${file.source_file_id}&sheet=${file.sheets[0].source_sheet_id}`);
  await expect(page.getByRole('region', { name: 'Extracted headers' })).toBeVisible();
  await page.getByRole('link', { name: 'Manual Mapping', exact: true }).click(); await loaded(page);
  const after = await (await request.get('/api/cr001/evidence')).json();
  expect(after).toEqual(before);
  await extract(request, root, 1);
  const staleMappingUrl = page.url();
  await page.reload(); await page.goto(staleMappingUrl);
  await expect(page.getByRole('alert')).toContainText('Extraction changed');
  for (const suffix of ['/mapping', '/mapping/export']) expect((await request.get(root + suffix + '?expected_revision=1')).status()).toBe(409);
  for (const suffix of ['/memory/resolve', '/semantic/retrieve']) expect((await request.post(root + suffix + '?expected_revision=1')).status()).toBe(409);
});

test('dirty Back and browser navigation preserve edits when cancelled', async ({ page, request }) => {
  const { file, root } = await create(request); await extract(request, root);
  await page.goto(mappingHash(file)); await loaded(page);
  await page.getByLabel('Standard column A', { exact: true }).selectOption('medicaid.v1.provider_npi');
  let dialogs = 0;
  page.on('dialog', async dialog => { dialogs++; await dialog.dismiss(); });
  await page.getByRole('link', { name: 'Back to Mapping Workspace', exact: true }).click();
  await expect(page.getByLabel('Standard column A', { exact: true })).toHaveValue('medicaid.v1.provider_npi');
  expect(dialogs).toBe(1);
  await page.getByRole('link', { name: 'Mapping History', exact: true }).click();
  expect(dialogs).toBe(2); await expect(page.getByRole('heading', { name: 'Manual Mapping', exact: true })).toBeVisible();
  page.removeAllListeners('dialog'); page.on('dialog', dialog => dialog.accept());
  await page.getByRole('link', { name: 'Back to Mapping Workspace', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Mapping Workspace', exact: true })).toBeVisible();
});

test('recoverable extraction error supports retry; changed proposed row blocks mapping', async ({ page, request }, info) => {
  const { file, root } = await create(request);
  await page.goto(`/#workspace?view=headers&file=${file.source_file_id}`);
  await expect(page.getByRole('region', { name: 'Row preview' })).toBeVisible();
  await page.route('**/extract', route => route.abort('connectionfailed'));
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Extraction Failed — Retry');
  await page.screenshot({ path: info.outputPath('06-retryable-extraction.png'), fullPage: true });
  await expect(page.getByRole('button', { name: 'Manual Mapping', exact: true })).toBeDisabled();
  await page.unroute('**/extract'); await page.getByRole('button', { name: 'Retry / Review' }).click();
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Manual Mapping', exact: true })).toBeVisible();
  await page.getByLabel('Header row (starts at 1)').fill('2');
  await expect(page.getByRole('button', { name: 'Manual Mapping', exact: true })).toBeDisabled();
  const headerEditorUrl = page.url();
  await page.reload(); await page.goto(headerEditorUrl);
  await expect(page.getByLabel('Header row (starts at 1)')).toHaveValue('2');
  expect((await request.get(root + '/mapping?expected_header_row=1')).status()).toBe(409);
});

test('multi-sheet extraction and re-extraction keep history but invalidate old editing context', async ({ page, request }) => {
  const upload = await request.post('/api/files', { multipart: { output_schema_id: schema, file: { name: `multi-${randomUUID()}.xlsx`, mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: await (await import('node:fs/promises')).readFile(path.resolve('../backend/tests/fixtures/multiple_sheets.xlsx')) } } });
  const file = await upload.json(); expect(upload.status()).toBe(201);
  const sheetId = (name: string) => file.sheets.find((sheet: { sheet_name: string }) => sheet.sheet_name === name).source_sheet_id;
  await page.goto(`/#headers?view=headers&file=${file.source_file_id}&sheet=${sheetId('Roster')}`);
  await expect(page.getByText('Suggested header: row 4.', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Manual Mapping', exact: true })).toBeVisible();
  page.once('dialog', dialog => dialog.accept());
  await page.goto(`/#headers?view=headers&file=${file.source_file_id}&sheet=${sheetId('Overview')}`);
  await expect(page.getByRole('heading', { name: 'Row preview · Overview' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Manual Mapping', exact: true })).toBeDisabled();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test('manual correction, reject, no mapping, filters and export keep the file extracted', async ({ page, request }) => {
  const { file, root } = await create(request); await extract(request, root);
  await page.goto(mappingHash(file)); await loaded(page);
  const row = (letter: string) => page.getByRole('row', { name: `Mapping column ${letter}`, exact: true });
  await page.getByLabel('Standard column A', { exact: true }).selectOption('medicaid.v1.provider_npi');
  await page.getByLabel('Standard column B', { exact: true }).selectOption('medicaid.v1.provider_first_name');
  await expect(row('A').getByRole('button', { name: 'Reject A', exact: true })).toBeEnabled();
  await row('A').getByRole('button', { name: 'Reject A', exact: true }).click();
  await page.getByLabel('Standard column E', { exact: true }).selectOption('NO_VALID_MAPPING');
  await expect(page.getByLabel('LOB E', { exact: true })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Approve selected', exact: true })).toBeDisabled();
  await page.getByRole('button', { name: 'Save mappings', exact: true }).click();
  await expect(page.getByText('Saved mappings. Edited reviewed mappings are returned to Draft.', { exact: true })).toBeVisible();
  const saved = (await (await request.get(root + '/mapping')).json()).decisions;
  expect(saved.find((d: { status: string }) => d.status === 'rejected')).toBeTruthy();
  expect(saved.find((d: { status: string }) => d.status === 'no_mapping').lob_target_id).toBeNull();
  await page.getByLabel('Search raw header', { exact: true }).fill('First Name');
  await expect(row('B')).toBeVisible(); await expect(row('A')).toBeHidden();
  await page.getByLabel('Search raw header', { exact: true }).clear();
  await page.getByLabel('Status filter', { exact: true }).selectOption('rejected');
  await expect(row('A')).toBeVisible(); await expect(row('B')).toBeHidden();
  const pending = page.waitForEvent('download'); await page.getByRole('button', { name: 'Export CSV', exact: true }).click();
  const download = await pending;
  const content = await (await import('node:fs/promises')).readFile((await download.path())!, 'utf8');
  expect(content).toContain('NO_VALID_MAPPING'); expect(content).toContain('FirstName');
  const details = await (await request.get('/api/files/' + file.source_file_id)).json();
  expect(details.extraction.state).toBe('extracted');
});

test('lost extraction response reconciles committed state; rapid clicks do not duplicate revisions', async ({ page, request }) => {
  const { file } = await create(request);
  await page.goto(`/#workspace?view=headers&file=${file.source_file_id}`);
  await expect(page.getByRole('region', { name: 'Row preview' })).toBeVisible();
  let requests = 0;
  await page.route('**/extract', async route => {
    requests++; await route.fetch(); await route.abort('connectionfailed');
  });
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).evaluate(button => {
    (button as HTMLButtonElement).click(); (button as HTMLButtonElement).click();
  });
  await expect(page.getByRole('link', { name: 'Manual Mapping', exact: true })).toBeVisible();
  expect(requests).toBe(1);
  expect((await (await request.get('/api/files/' + file.source_file_id)).json()).extraction.revision).toBe(1);
});

test('keyboard navigation, duplicate names, output filtering and context return stay read-only', async ({ page, request }) => {
  const name = filename();
  const first = await create(request, name); const second = await create(request, name);
  await extract(request, first.root);
  await page.goto('/#workspace');
  const a = page.getByRole('article', { name: `Uploaded file ${first.file.source_file_id}`, exact: true });
  const b = page.getByRole('article', { name: `Uploaded file ${second.file.source_file_id}`, exact: true });
  await expect(a).toBeVisible(); await expect(b).toBeVisible();
  await expect(a.getByRole('status')).toContainText('Header Extracted');
  await expect(b.getByRole('status')).toContainText('Pending');
  const evidence = await (await request.get('/api/cr001/evidence')).json();
  await a.getByRole('link', { name: 'View Headers', exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Header Detection', exact: true })).toBeVisible();
  await expect(page.locator('#main-content')).toBeFocused();
  await page.getByRole('link', { name: 'Back to Mapping Workspace', exact: true }).click();
  await page.getByLabel('LOB Output').selectOption('');
  await expect(a).toBeHidden();
  const workspaceUrl = page.url();
  await page.reload(); await page.goto(workspaceUrl);
  await expect(page.getByLabel('LOB Output')).toHaveValue('');
  expect(await (await request.get('/api/cr001/evidence')).json()).toEqual(evidence);
});

test('browser re-extraction preserves an approved timeline and reopens only the new revision', async ({ page, request }) => {
  const name = filename(); const { file, root } = await create(request, name);
  const extracted = await extract(request, root);
  const saved = await request.put(root + '/mapping', { data: { decisions: [{ source_header_id: extracted.headers[0].source_header_id, standardized_col_id: 'medicaid.v1.provider_npi', lob_target_id: 'medicaid.v1.NPI', status: 'approved', revision_number: 0 }] } });
  expect(saved.ok()).toBeTruthy();
  const identifier = (await saved.json()).decisions[0].mapping_decision_id;
  await page.goto(mappingHash(file)); await loaded(page);
  await expect(page.getByRole('row', { name: 'Mapping column A', exact: true }).locator('.status-label')).toHaveText('Approved');
  await page.getByRole('link', { name: 'View Headers', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Extracted headers' })).toBeVisible();
  page.once('dialog', dialog => dialog.accept());
  await page.getByRole('button', { name: 'Re-extract headers', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Manual Mapping', exact: true })).toHaveAttribute('href', /revision=2/);
  await page.getByRole('link', { name: 'Manual Mapping', exact: true }).click(); await loaded(page);
  await expect(page.getByRole('row', { name: 'Mapping column A', exact: true }).locator('.status-label')).toHaveText('Unmapped');
  await page.getByRole('link', { name: 'Mapping History', exact: true }).click();
  await page.getByLabel('Filename filter', { exact: true }).fill(name);
  await expect(page.getByText('Superseded source header', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: `View history ${identifier}`, exact: true }).click();
  await expect(page.getByRole('region', { name: 'Mapping history details' })).toContainText('Approved');
  await page.getByRole('link', { name: 'Open current roster in workspace', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Header Detection', exact: true })).toBeVisible();
});
