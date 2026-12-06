import { mkdir } from 'node:fs/promises';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { expect, test } from '@playwright/test';
import type { APIRequestContext, Page } from '@playwright/test';

test.use({ actionTimeout: 15000 });
const canonical = 'synthetic.member_id'; const other = 'synthetic.member_first_name'; const lob = 'synthetic.demographics';
async function upload(request: APIRequestContext, headers: string[], context = `MEDICAID_TX_R${randomUUID().replaceAll('-', '')}_Example`) {
  const response = await request.post('/api/files', { multipart: { file: { name: context + '_20261016T183000.csv', mimeType: 'text/csv', buffer: Buffer.from(headers.join(',') + '\n' + headers.map(() => 'SYNTHETIC_ONLY').join(',') + '\n') } } });
  expect(response.status()).toBe(201);
  const file = await response.json(); const sheet = file.sheets[0];
  const scope = `/api/files/${file.source_file_id}/sheets/${sheet.source_sheet_id}`;
  expect((await request.post(scope + '/extract', { data: { header_row: 0 } })).status()).toBe(200);
  const extracted = await (await request.get(scope + '/headers')).json();
  return { file, scope, headers: extracted.headers ?? extracted };
}
async function open(page: Page, id: string) {
  await page.goto(`/#workspace?file=${id}`);
  await page.getByRole('link', { name: 'Manual Mapping', exact: true }).click();
  await expect(page.getByText('Saved state loaded', { exact: true })).toBeVisible();
}
async function resolve(page: Page) {
  await page.getByRole('button', { name: 'Resolve memory', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Resolve memory', exact: true })).toBeEnabled();
}
async function save(page: Page, scope: string) {
  const response = page.waitForResponse(response => new URL(response.url()).pathname.endsWith(scope + '/mapping') && response.request().method() === 'PUT');
  await page.getByRole('button', { name: 'Save mappings', exact: true }).click();
  expect((await response).status()).toBe(200);
  await expect(page.getByRole('button', { name: 'Save mappings', exact: true })).toBeDisabled();
}
const mappingRow = (page: Page, letter = 'A') => page.getByRole('row', { name: `Mapping column ${letter}`, exact: true });

test('Tier 1 apply/save, exact Tier 0, similar Tier 2, and manual override retain truthful provenance', async ({ page, request }) => {
  test.setTimeout(120000);
  const token = randomUUID().replaceAll('-', '');
  const names = Array.from({ length: 10 }, (_, index) => `memory ${token} field ${index}`);
  const context = `MEDICAID_TX_R${token}_Example`;
  const source = await upload(request, names, context);
  await open(page, source.file.source_file_id);
  await mappingRow(page).getByLabel('Standard column A', { exact: true }).selectOption(canonical);
  await mappingRow(page).getByLabel('LOB A', { exact: true }).selectOption(lob);
  await mappingRow(page).getByRole('button', { name: 'Approve A', exact: true }).click();
  await save(page, source.scope);
  const same = await upload(request, [names[0], `new ${token}`], context);
  await open(page, same.file.source_file_id); await resolve(page);
  await expect(page.getByText('Tier 1: 1', { exact: true })).toBeVisible();
  expect((await (await request.get(same.scope + '/mapping')).json()).decisions).toEqual([]);
  await page.getByRole('button', { name: 'Apply Memory Suggestions' }).click();
  await expect(mappingRow(page).getByText('Draft', { exact: true })).toBeVisible();
  expect((await (await request.get(same.scope + '/mapping')).json()).decisions).toEqual([]);
  await save(page, same.scope);
  let saved = (await (await request.get(same.scope + '/mapping')).json()).decisions[0];
  expect(saved).toMatchObject({ status: 'draft', tier_used: 'tier_1', confidence: null, reviewed_at: null });
  expect(saved.provenance_json.memory_entry_ids.length).toBeGreaterThan(0);
  await mkdir(path.resolve('../.local/cr001-tests/legacy/phase-6'), { recursive: true });
  await page.getByRole('region', { name: 'Mapping memory suggestions' }).screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-6/tier-1.png') });
  await mappingRow(page).getByLabel('Standard column A', { exact: true }).selectOption(other); await save(page, same.scope);
  saved = (await (await request.get(same.scope + '/mapping')).json()).decisions[0];
  expect(saved.tier_used).toBe('manual'); expect(Object.keys(saved.provenance_json)).toEqual(['governance']);
  const exact = await upload(request, names);
  await open(page, exact.file.source_file_id); await resolve(page);
  await expect(page.getByText('Tier 0: 1', { exact: true })).toBeVisible();
  await page.getByRole('region', { name: 'Mapping memory suggestions' }).screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-6/tier-0.png') });
  const similar = await upload(request, [...names, `extra ${token}`]);
  await open(page, similar.file.source_file_id); await resolve(page);
  await expect(page.getByText('Tier 2: 1', { exact: true })).toBeVisible();
  await expect(mappingRow(page)).toContainText('overlap 0.909');
  await page.getByRole('region', { name: 'Manual mapping workspace', exact: true }).screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-6/tier-2.png') });
});

test('manual staging is approved in Tier 3 Review before runtime reuse; rejection stays staged', async ({ page, request }) => {
  test.setTimeout(120000);
  const header = 'curated ' + randomUUID().replaceAll('-', '');
  await page.goto('/#settings');
  const panel = page.getByRole('region', { name: 'Tier 3 memory registry', exact: true });
  const stagedRow = (name: string) => panel.getByRole('row').filter({ has: page.getByRole('cell', { name, exact: true }) });
  await panel.getByText('Stage a manual registry candidate', { exact: true }).click();
  await panel.getByLabel('Staging header', { exact: true }).fill(header);
  await panel.getByLabel('Staging standard column', { exact: true }).selectOption(canonical);
  await panel.getByLabel('Staging LOB target', { exact: true }).selectOption(lob);
  await panel.getByLabel('Staging reasoning summary', { exact: true }).fill('Manually curated synthetic knowledge.');
  const created = page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/api/tier3/staging') && response.request().method() === 'POST');
  await panel.getByRole('button', { name: 'Create staging entry' }).click(); expect((await created).status()).toBe(201);
  await expect(stagedRow(header).getByRole('button', { name: 'Approve entry' })).toBeVisible();
  const target = await upload(request, [header]);
  const before = await (await request.post(target.scope + '/memory/resolve')).json();
  expect(before.suggestions[0].resolution).toBe('no_match');
  const approved = page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/approve') && response.request().method() === 'POST');
  await stagedRow(header).getByRole('button', { name: 'Approve entry' }).click(); expect((await approved).status()).toBe(200);
  await panel.getByRole('button', { name: 'Production registry' }).click();
  await expect(panel.getByRole('cell', { name: header, exact: true })).toBeVisible();
  await expect(stagedRow(header).getByRole('button', { name: 'Deactivate entry' })).toBeVisible();
  await mkdir(path.resolve('../.local/cr001-tests/legacy/phase-6'), { recursive: true });
  await panel.screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-6/tier-3-registry.png') });
  await open(page, target.file.source_file_id); await resolve(page);
  await expect(page.getByText('Tier 3: 1', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Apply Memory Suggestions' }).click(); await save(page, target.scope);
  const saved = (await (await request.get(target.scope + '/mapping')).json()).decisions[0];
  expect(saved.status).toBe('draft'); expect(saved.tier_used).toBe('tier_3');
  const candidate = await request.post('/api/tier3/staging', { data: { normalized_header: header + ' rejected', canonical_id: canonical, lob_target_id: lob, decision_kind: 'mapping', reasoning_summary: 'Synthetic rejected candidate.' } });
  expect(candidate.status()).toBe(201);
  await page.getByRole('link', { name: 'Tier 3 Review', exact: true }).click();
  const rejectedRow = stagedRow(header + ' rejected');
  await rejectedRow.getByRole('button', { name: 'Reject entry' }).click();
  await expect(panel.getByText('Review action saved with its audit event.')).toBeVisible();
  await panel.getByRole('button', { name: 'Rejected', exact: true }).click();
  await expect(rejectedRow.getByRole('cell', { name: 'rejected', exact: true })).toBeVisible();
  await expect(rejectedRow.getByRole('button', { name: 'Approve entry' })).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-6/mobile-registry.png'), fullPage: true });
});

test('conflicting trusted exact history stops before a broader registry match', async ({ page, request }) => {
  test.setTimeout(90000);
  const name = 'conflict ' + randomUUID().replaceAll('-', '');
  const first = await upload(request, [name]); const second = await upload(request, [name]);
  for (const [source, id] of [[first, canonical], [second, other]] as const) {
    const response = await request.put(source.scope + '/mapping', { data: { decisions: [{ source_header_id: source.headers[0].source_header_id, standardized_col_id: id, lob_target_id: lob, status: 'approved', revision_number: 0 }] } });
    expect(response.status()).toBe(200);
  }
  const staged = await (await request.post('/api/tier3/staging', { data: { normalized_header: name, canonical_id: canonical, lob_target_id: lob, decision_kind: 'mapping', reasoning_summary: 'Broader synthetic candidate.' } })).json();
  expect((await request.post(`/api/tier3/staging/${staged.tier3_staging_id}/approve`)).status()).toBe(200);
  const target = await upload(request, [name]);
  await open(page, target.file.source_file_id); await resolve(page);
  await expect(page.getByText(/Memory conflict — manual review required/).first()).toBeVisible();
  await expect(page.getByText('Conflicts: 1', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Apply Memory Suggestions' })).toBeDisabled();
  await expect(mappingRow(page).getByText('Unmapped', { exact: true })).toBeVisible();
  const result = await (await request.post(target.scope + '/memory/resolve')).json();
  expect(result.suggestions[0].trace).toEqual([{ tier: 'tier_0', resolution: 'conflict' }]);
  await mkdir(path.resolve('../.local/cr001-tests/legacy/phase-6'), { recursive: true });
  await page.getByRole('region', { name: 'Mapping memory suggestions' }).screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-6/conflict-stop.png') });
});

test('negative memory is saved as a draft until explicitly confirmed by the reviewer', async ({ page, request }) => {
  test.setTimeout(90000);
  const header = 'negative ' + randomUUID().replaceAll('-', '');
  const source = await upload(request, [header]);
  expect((await request.put(source.scope + '/mapping', { data: { decisions: [{ source_header_id: source.headers[0].source_header_id, standardized_col_id: null, lob_target_id: null, status: 'no_mapping', revision_number: 0 }] } })).status()).toBe(200);
  const target = await upload(request, [header]);
  await open(page, target.file.source_file_id); await resolve(page);
  await page.getByRole('button', { name: 'Apply Memory Suggestions' }).click();
  await expect(mappingRow(page).getByText('Draft', { exact: true })).toBeVisible();
  await save(page, target.scope);
  let saved = (await (await request.get(target.scope + '/mapping')).json()).decisions[0];
  expect(saved).toMatchObject({ status: 'draft', reviewed_at: null, standardized_col_id: null, lob_target_id: null, tier_used: 'tier_0', confidence: null });
  const mappingUrl = page.url();
  await page.reload();
  await page.goto(mappingUrl);
  await expect(mappingRow(page).getByText('Draft', { exact: true })).toBeVisible();
  await mappingRow(page).getByRole('button', { name: 'Approve A', exact: true }).click();
  await save(page, target.scope);
  saved = (await (await request.get(target.scope + '/mapping')).json()).decisions[0];
  expect(saved.status).toBe('no_mapping'); expect(saved.reviewed_at).toBeTruthy();
  await mkdir(path.resolve('../.local/cr001-tests/legacy/phase-6'), { recursive: true });
  await page.getByRole('region', { name: 'Manual mapping workspace', exact: true }).screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-6/negative-memory.png') });
});
