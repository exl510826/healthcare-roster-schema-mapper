import { randomUUID } from 'node:crypto';
import { mkdir } from 'node:fs/promises';
import path from 'node:path';
import { expect, test } from '@playwright/test';
import type { APIRequestContext, Page } from '@playwright/test';
test.setTimeout(300000);
test.use({ actionTimeout: 20000 });
const root = path.resolve('../.local/cr001-tests/legacy/phase-8');
const row = (page: Page) => page.getByRole('row', { name: 'Mapping column A', exact: true });
async function open(page: Page, request: APIRequestContext, kind: string) {
  const response = await request.post('/api/semantic/rebuild', { timeout: 180000 }); expect(response.status()).toBe(200); expect((await response.json()).status).toBe('ready');
  const fileResponse = await request.post('/api/files', { multipart: { file: { name: `MEDICAID_TX_R${randomUUID().replaceAll('-', '')}_Example_20261017T120000.csv`, mimeType: 'text/csv', buffer: Buffer.from(`member identifier phase8 ${kind} ${randomUUID()}\nSYNTHETIC_PRIVATE_SAMPLE\n`) } } }); expect(fileResponse.status()).toBe(201);
  const file = await fileResponse.json(); const scope = `/api/files/${file.source_file_id}/sheets/${file.sheets[0].source_sheet_id}`;
  expect((await request.post(scope + '/extract', { data: { header_row: 0 } })).status()).toBe(200);
  await page.goto(`/#workspace?file=${file.source_file_id}`); await page.getByRole('link', { name: 'Manual Mapping', exact: true }).click();
  await expect(page.getByText('Saved state loaded', { exact: true })).toBeVisible();
  const retrieved = page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/semantic/retrieve'), { timeout: 180000 });
  await page.getByRole('button', { name: 'Retrieve semantic candidates', exact: true }).click(); expect((await retrieved).status()).toBe(200);
  const reasoning = page.waitForResponse(response => new URL(response.url()).pathname.endsWith(scope + '/reason'), { timeout: 240000 });
  await row(page).getByRole('button', { name: 'Get AI recommendation', exact: true }).click(); const reasoned = await reasoning; expect(reasoned.status()).toBe(200);
  return { scope, result: await reasoned.json() };
}
async function save(page: Page, request: APIRequestContext, scope: string) {
  const pending = page.waitForResponse(response => new URL(response.url()).pathname.endsWith(scope + '/mapping') && response.request().method() === 'PUT', { timeout: 180000 });
  await page.getByRole('button', { name: 'Save mappings', exact: true }).click(); expect((await pending).status()).toBe(200);
  await expect(page.getByRole('button', { name: 'Save mappings', exact: true })).toBeDisabled();
  return (await (await request.get(scope + '/mapping')).json()).decisions[0];
}
async function evidence(page: Page, name: string) { await mkdir(root, { recursive: true }); await page.getByRole('region', { name: 'Manual mapping workspace', exact: true }).screenshot({ path: path.join(root, name + '.png') }); }

for (const kind of ['clear', 'ambiguous', 'fallback']) test(`${kind} recommendation requires human acceptance and saves truthful tier`, async ({ page, request }) => {
  const { scope, result } = await open(page, request, kind);
  const source = kind === 'clear' ? 'jev' : 'qwen'; expect(result.recommendation_source).toBe(source);
  if (source === 'jev') expect(result.qwen).toBeNull();
  expect((await (await request.get(scope + '/mapping')).json()).decisions).toEqual([]);
  await expect(row(page).getByLabel('Standard column A', { exact: true })).toHaveValue('');
  await row(page).getByRole('button', { name: `Accept ${source === 'jev' ? 'JEV' : 'Qwen'} recommendation`, exact: true }).click();
  await expect(row(page).getByLabel('LOB A', { exact: true })).toHaveValue(result.default_lob_target_id);
  await expect(row(page).getByLabel('LOB A', { exact: true })).toBeEnabled();
  await expect(row(page).getByText('Draft', { exact: true })).toBeVisible();
  const saved = await save(page, request, scope); expect(saved.tier_used).toBe(source === 'jev' ? 'jev' : 'slm'); expect(saved.confidence).toBeNull(); expect(saved.reviewed_at).toBeNull();
  expect(saved.provenance_json.semantic_index_version_id).toBe(result.semantic_index_version_id);
  expect(result.tier3_staging_id).toBeTruthy(); await evidence(page, kind);
});

test('manual override retains original AI recommendation', async ({ page, request }) => {
  const { scope, result } = await open(page, request, 'clear override');
  const other = result.canonical_id === 'synthetic.member_id' ? 'synthetic.member_first_name' : 'synthetic.member_id';
  await row(page).getByLabel('Standard column A', { exact: true }).selectOption(other);
  await expect(row(page).getByLabel('LOB A', { exact: true })).toHaveValue('synthetic.demographics');
  const saved = await save(page, request, scope); expect(saved.tier_used).toBe('manual'); expect(saved.standardized_col_id).toBe(other);
  expect(saved.provenance_json.original_recommendation.canonical_id).toBe(result.canonical_id); await evidence(page, 'manual-override');
});

test('both AI failures leave Top-K and manual mapping available', async ({ page, request }) => {
  const { scope, result } = await open(page, request, 'both failed'); expect(result.decision).toBe('needs_review'); expect(result.tier3_staging_id).toBeNull();
  await expect(row(page).getByText('AI: Needs Review', { exact: true })).toBeVisible();
  await row(page).getByLabel('Standard column A', { exact: true }).selectOption('synthetic.member_id');
  const saved = await save(page, request, scope); expect(saved.tier_used).toBe('manual'); await evidence(page, 'failure-manual');
});

test('real paid JEV bounded decision stays human-reviewed', async ({ page, request }) => {
  test.skip(process.env.RUN_LIVE_PROVIDER_TESTS !== '1', 'Optional paid provider probe requires explicit opt-in.');
  const { scope, result } = await open(page, request, 'live jev');
  expect(result.jev.status).toBe('ok'); expect(result.jev.model).not.toContain('synthetic');
  expect(result.recommendation_source).toBe('jev'); expect(result.qwen).toBeNull();
  await row(page).getByRole('button', { name: 'Accept JEV recommendation', exact: true }).click();
  const saved = await save(page, request, scope); expect(saved.tier_used).toBe('jev'); await evidence(page, 'live-jev');
});

test('real local Qwen reasoning handles JEV unavailability', async ({ page, request }) => {
  test.skip(process.env.RUN_LIVE_PROVIDER_TESTS !== '1', 'Optional live model probe requires explicit opt-in.');
  const { scope, result } = await open(page, request, 'live fallback'); expect(result.jev.status).toBe('unavailable'); expect(result.qwen.status).toBe('ok');
  expect(result.recommendation_source).toBe('qwen'); expect(result.qwen.reasoning_summary).not.toContain('<think>');
  await row(page).getByRole('button', { name: 'Accept Qwen recommendation', exact: true }).click();
  const saved = await save(page, request, scope); expect(saved.tier_used).toBe('slm'); await evidence(page, 'live-qwen');
});
