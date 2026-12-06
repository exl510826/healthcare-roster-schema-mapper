import { mkdir } from 'node:fs/promises';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { expect, test } from '@playwright/test';
import type { APIRequestContext, Page } from '@playwright/test';

test.use({ actionTimeout: 20000 });
const root = path.resolve('../.local/cr001-tests/legacy/phase-7');
async function upload(request: APIRequestContext, header: string) {
  const fileResponse = await request.post('/api/files', { multipart: { file: { name: `MEDICAID_TX_R${randomUUID().replaceAll('-', '')}_Example_20261017T010000.csv`, mimeType: 'text/csv', buffer: Buffer.from(header + '\nSYNTHETIC_PRIVATE_SAMPLE\n') } } });
  expect(fileResponse.status()).toBe(201); const file = await fileResponse.json();
  const scope = `/api/files/${file.source_file_id}/sheets/${file.sheets[0].source_sheet_id}`;
  const extracted = await request.post(scope + '/extract', { data: { header_row: 0 } }); expect(extracted.status()).toBe(200);
  return { file, scope, header: (await extracted.json()).headers[0] };
}
async function open(page: Page, fileId: string) { await page.goto(`/#workspace?file=${fileId}`); await page.getByRole('link', { name: 'Manual Mapping', exact: true }).click(); await expect(page.getByText('Saved state loaded', { exact: true })).toBeVisible(); }
const row = (page: Page) => page.getByRole('row', { name: 'Mapping column A', exact: true });
async function retrieve(page: Page, scope: string) {
  const pending = page.waitForResponse(response => new URL(response.url()).pathname.endsWith(scope + '/semantic/retrieve'), { timeout: 180000 });
  await page.getByRole('button', { name: 'Retrieve semantic candidates', exact: true }).click();
  const response = await pending; expect(response.status()).toBe(200); return (await response.json()).rows[0];
}
async function save(page: Page, scope: string) {
  const pending = page.waitForResponse(response => new URL(response.url()).pathname.endsWith(scope + '/mapping') && response.request().method() === 'PUT', { timeout: 180000 });
  await page.getByRole('button', { name: 'Save mappings', exact: true }).click(); expect((await pending).status()).toBe(200);
  await expect(page.getByRole('button', { name: 'Save mappings', exact: true })).toBeDisabled();
}
async function ready(request: APIRequestContext) { const response = await request.post('/api/semantic/rebuild', { timeout: 180000 }); expect(response.status()).toBe(200); expect((await response.json()).status).toBe('ready'); }

test('real local Top-K candidate #2 selects, stages and saves verified human provenance', async ({ page, request }) => {
  test.setTimeout(240000);
  await page.goto('/#settings');
  const settings = page.getByRole('region', { name: 'Semantic retrieval settings', exact: true });
  await expect(settings.getByRole('button', { name: 'Rebuild Index', exact: true })).toBeEnabled({ timeout: 30000 });
  const pending = page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/api/semantic/rebuild') && response.request().method() === 'POST', { timeout: 180000 });
  await settings.getByRole('button', { name: 'Rebuild Index', exact: true }).click(); expect((await pending).status()).toBe(200);
  await expect(settings.getByText('Ready', { exact: true })).toBeVisible({ timeout: 30000 });
  await mkdir(root, { recursive: true }); await settings.screenshot({ path: path.join(root, 'index-ready.png') });
  const source = await upload(request, 'member birth date semantic ' + randomUUID());
  await open(page, source.file.source_file_id);
  const result = await retrieve(page, source.scope);
  expect(result.retrieval_status).toBe('semantic_retrieved'); expect(result.candidates.length).toBe(5);
  const headers = await page.getByRole('region', { name: 'Manual mapping workspace', exact: true }).getByRole('columnheader').allTextContents();
  expect(headers.indexOf('Top-K Candidates')).toBe(headers.indexOf('Standard Column') + 1);
  const chosen = result.candidates[1]; const chip = row(page).locator('.candidate-chip').nth(1);
  await chip.click(); await expect(chip).toHaveAttribute('aria-pressed', 'true'); await expect(chip).toContainText('✓');
  await expect(row(page).getByLabel('Standard column A', { exact: true })).toHaveValue(chosen.canonical_id);
  await expect(row(page).getByLabel('LOB A', { exact: true })).toHaveValue('synthetic.demographics');
  await expect(page.getByText('1 unsaved row(s)', { exact: true })).toBeVisible(); await expect(row(page).getByText('Draft', { exact: true })).toBeVisible();
  expect((await (await request.get(source.scope + '/mapping')).json()).decisions).toEqual([]);
  await expect(row(page).getByRole('button', { name: 'NO_VALID_MAPPING', exact: true })).toBeVisible();
  await row(page).getByLabel('LOB A', { exact: true }).selectOption('synthetic.demographics');
  await save(page, source.scope);
  const saved = (await (await request.get(source.scope + '/mapping')).json()).decisions[0];
  expect(saved).toMatchObject({ tier_used: 'manual', status: 'draft', confidence: null, reviewed_at: null });
  expect(saved.provenance_json).toMatchObject({ source: 'semantic_retrieval', selected_by: 'user', semantic_index_version_id: result.semantic_index_version_id, candidate_rank: 2 });
  expect(saved.provenance_json.similarity_score).toBeCloseTo(chosen.similarity_score, 8);
  await page.getByRole('region', { name: 'Manual mapping workspace', exact: true }).screenshot({ path: path.join(root, 'selected-candidate.png') });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: path.join(root, 'mobile-candidates.png'), fullPage: true });
});

test('stale index blocks retrieval while manual mapping remains available', async ({ page, request }) => {
  test.setTimeout(240000); await ready(request);
  const original = await (await request.get('/api/canonical-columns/synthetic.member_id')).json();
  const fields = ['canonical_id', 'canonical_name', 'description', 'domain', 'data_type', 'business_definition', 'negative_keywords', 'example_values', 'valid_lob_target_ids', 'active'];
  const editable = { ...Object.fromEntries(fields.map(field => [field, original[field]])), alias_records: original.alias_records.map((item: { alias_text: string; alias_type: string; active: boolean }) => ({ alias_text: item.alias_text, alias_type: item.alias_type, active: item.active })) };
  try {
    expect((await request.put('/api/canonical-columns/synthetic.member_id', { data: { ...editable, description: original.description + ' Synthetic stale-index browser check.' } })).status()).toBe(200);
    expect((await (await request.get('/api/semantic/status')).json()).status).toBe('stale');
    const source = await upload(request, 'unresolved stale ' + randomUUID()); await open(page, source.file.source_file_id);
    const result = await retrieve(page, source.scope); expect(result.retrieval_status).toBe('semantic_unavailable'); expect(result.candidates).toEqual([]);
    await expect(row(page)).toContainText('Semantic retrieval unavailable.');
    await row(page).getByLabel('Standard column A', { exact: true }).selectOption('synthetic.member_id'); await row(page).getByLabel('LOB A', { exact: true }).selectOption('synthetic.demographics'); await save(page, source.scope);
    expect(Object.keys((await (await request.get(source.scope + '/mapping')).json()).decisions[0].provenance_json)).toEqual(['governance']);
    await page.getByRole('link', { name: 'System Information', exact: true }).click();
    const settings = page.getByRole('region', { name: 'Semantic retrieval settings', exact: true });
    await expect(settings.getByText('Stale', { exact: true })).toBeVisible({ timeout: 30000 });
    await mkdir(root, { recursive: true }); await settings.screenshot({ path: path.join(root, 'index-stale.png') });
  } finally {
    expect((await request.put('/api/canonical-columns/synthetic.member_id', { data: editable })).status()).toBe(200); await ready(request);
  }
});

test('memory matches and conflicts show no semantic chips', async ({ page, request }) => {
  test.setTimeout(180000); await ready(request);
  const name = 'semantic memory bypass ' + randomUUID();
  const source = await upload(request, name); const target = await upload(request, name);
  const approve = async (scope: string, headerId: string, canonical: string) => expect((await request.put(scope + '/mapping', { data: { decisions: [{ source_header_id: headerId, standardized_col_id: canonical, lob_target_id: 'synthetic.demographics', status: 'approved', revision_number: 0 }] } })).status()).toBe(200);
  await approve(source.scope, source.header.source_header_id, 'synthetic.member_id');
  await open(page, target.file.source_file_id);
  expect((await retrieve(page, target.scope)).retrieval_status).toBe('memory_resolved');
  await expect(row(page).getByLabel('No semantic candidates')).toContainText('—'); await expect(row(page).locator('.candidate-chip')).toHaveCount(0);
  await approve(target.scope, target.header.source_header_id, 'synthetic.member_first_name');
  const conflict = await upload(request, name); await open(page, conflict.file.source_file_id);
  expect((await retrieve(page, conflict.scope)).retrieval_status).toBe('memory_conflict');
  await expect(row(page).locator('.candidate-chip')).toHaveCount(0);
  await mkdir(root, { recursive: true }); await row(page).screenshot({ path: path.join(root, 'memory-bypass.png') });
});
