import { readFile, mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { expect, test, type Page, type APIRequestContext } from '@playwright/test';

const directory = path.resolve('../backend/data/phase10/fixtures');
const manifest = JSON.parse(await readFile(path.join(directory, 'manifest.json'), 'utf8'));
type Fixture = { scenario: string; filename: string; columns: { raw_col: string; standardized_col_name: string | null; lob_target: string | null }[] };
const fixture = (scenario: string): Fixture => manifest.fixtures.find((item: Fixture) => item.scenario === scenario);
const row = (page: Page, letter = 'A') => page.getByRole('row', { name: `Mapping column ${letter}`, exact: true });
const letter = (index: number) => index < 26 ? String.fromCharCode(65 + index) : 'A' + String.fromCharCode(65 + index - 26);
const evidence: Record<string, unknown> = {};
async function capture(page: Page, scenario: string) {
  await mkdir(path.resolve('../.local/cr001-tests/legacy/phase-10'), { recursive: true });
  await page.getByRole('region', { name: 'Manual mapping workspace', exact: true }).screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-10', scenario + '.png'), animations: 'disabled' });
}
async function open(page: Page, scenario: string) {
  await page.goto('/#workspace');
  await expect(page.getByLabel('LOB Output')).toHaveValue('MEDICAID_PROVIDER_DEMOGRAPHICS_V1');
  const uploaded = page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/api/files') && response.request().method() === 'POST');
  await page.getByLabel('Roster file', { exact: true }).setInputFiles(path.join(directory, fixture(scenario).filename));
  const file = await (await uploaded).json();
  await expect(page.getByText(fixture(scenario).filename, { exact: true })).toBeVisible();
  await page.getByRole('article').filter({ has: page.getByRole('heading', { name: fixture(scenario).filename, exact: true }) }).getByRole('link', { name: 'Header Detection', exact: true }).click();
  await page.getByLabel('Header row (starts at 1)').fill('1');
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await page.getByRole('link', { name: 'Manual Mapping', exact: true }).click();
  await expect(row(page)).toBeVisible();
  const scope = `/api/files/${file.source_file_id}/sheets/${file.sheets[0].source_sheet_id}`;
  evidence[scenario] = { file_id: file.source_file_id, scope };
  return scope;
}
async function save(page: Page, request: APIRequestContext, scope: string) {
  await page.getByRole('button', { name: 'Save mappings', exact: true }).click();
  await expect(page.getByText('Saved mappings. Edited reviewed mappings are returned to Draft.', { exact: true })).toBeVisible({ timeout: 120000 });
  const response = await request.get(scope + '/mapping'); expect(response.status()).toBe(200);
  return (await response.json()).decisions;
}
test.afterAll(async () => { await mkdir(path.resolve('../reports'), { recursive: true }); await writeFile(path.resolve('../reports/phase10-browser-rosters.json'), JSON.stringify(evidence, null, 2)); });

test('baseline upload, deterministic targets, individual approval, save, reopen and exports', async ({ page, request }) => {
  const scope = await open(page, 'baseline');
  await row(page).getByLabel('Standard column A', { exact: true }).selectOption('medicaid.v1.provider_npi');
  await expect(row(page).getByLabel('LOB A', { exact: true })).toHaveValue('medicaid.v1.NPI');
  await page.getByRole('button', { name: 'Resolve memory', exact: true }).click();
  await page.getByRole('button', { name: 'Apply Memory Suggestions', exact: true }).click();
  for (const [index, expected] of fixture('baseline').columns.entries()) {
    const position = letter(index);
    await expect(row(page, position).getByLabel(`LOB ${position}`, { exact: true })).toHaveValue('medicaid.v1.' + expected.lob_target);
    await row(page, position).getByRole('button', { name: `Approve ${position}`, exact: true }).click();
  }
  const saved = await save(page, request, scope); expect(saved).toHaveLength(28);
  expect(saved.every((item: { status: string }) => item.status === 'approved')).toBe(true);
  const mappingUrl = page.url();
  await page.reload();
  await page.goto(mappingUrl);
  await expect(row(page).getByText('Approved', { exact: true })).toBeVisible();
  for (const format of ['CSV', 'JSON']) {
    const download = page.waitForEvent('download'); await page.getByRole('button', { name: 'Export ' + format, exact: true }).click();
    expect((await download).suggestedFilename()).toContain(format.toLowerCase());
  }
  const exported = await (await request.get(scope + '/mapping/export?format=json')).json();
  expect(exported[0]).toMatchObject({ raw_col: 'NPI', lob_target_name: 'NPI', source_lob: 'MEDICAID', output_schema_version: 1 });
  await capture(page, 'baseline');
});

for (const scenario of ['tier_0', 'tier_1', 'tier_2', 'tier_3']) test(scenario + ' applies the certified memory tier and saves truthful provenance', async ({ page, request }) => {
  const scope = await open(page, scenario);
  const pending = page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/memory/resolve'));
  await page.getByRole('button', { name: 'Resolve memory', exact: true }).click();
  const result = await (await pending).json();
  const expected = fixture(scenario).columns;
  for (const [index, column] of expected.entries()) if (column.standardized_col_name) expect(result.suggestions[index]).toMatchObject({ resolution: 'matched', tier: scenario, standardized_col_id: 'medicaid.v1.' + column.standardized_col_name.toLowerCase(), lob_target_id: 'medicaid.v1.' + column.lob_target });
  await page.getByRole('button', { name: 'Apply Memory Suggestions', exact: true }).click();
  const saved = await save(page, request, scope);
  expect(saved.every((item: { tier_used: string }) => item.tier_used === scenario)).toBe(true);
  await capture(page, scenario);
});

test('real local semantic candidates select only canonicals and derive output targets', async ({ page, request }) => {
  const scope = await open(page, 'semantic');
  const pending = page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/semantic/retrieve'), { timeout: 180000 });
  await page.getByRole('button', { name: 'Retrieve semantic candidates', exact: true }).click();
  const result = await (await pending).json();
  for (const [index, expected] of fixture('semantic').columns.entries()) {
    expect(result.rows[index].candidates.some((item: { canonical_name: string }) => item.canonical_name === expected.standardized_col_name)).toBe(true);
    const position = letter(index);
    await row(page, position).getByRole('button', { name: new RegExp('^' + expected.standardized_col_name) }).click();
    await expect(row(page, position).getByLabel(`LOB ${position}`, { exact: true })).toHaveValue('medicaid.v1.' + expected.lob_target);
  }
  const saved = await save(page, request, scope); expect(saved).toHaveLength(4);
  expect(saved.every((item: { provenance_json: { source: string } }) => item.provenance_json.source === 'semantic_retrieval')).toBe(true);
  await capture(page, 'semantic');
});

test('metadata fields require explicit No Mapping and persist null IDs', async ({ page, request }) => {
  const scope = await open(page, 'no_mapping');
  for (let index = 0; index < 5; index++) await row(page, letter(index)).getByLabel(`Standard column ${letter(index)}`, { exact: true }).selectOption('NO_VALID_MAPPING');
  const saved = await save(page, request, scope);
  expect(saved).toHaveLength(5); expect(saved.every((item: { status: string; standardized_col_id: string | null; lob_target_id: string | null }) => item.status === 'no_mapping' && item.standardized_col_id === null && item.lob_target_id === null)).toBe(true);
  await capture(page, 'no-mapping');
});

test('backend rejects invalid target and UI displays duplicate canonical review', async ({ page, request }) => {
  const scope = await open(page, 'semantic');
  const workspace = await (await request.get(scope + '/mapping')).json();
  const invalid = await request.put(scope + '/mapping', { data: { decisions: [{ source_header_id: workspace.headers[0].source_header_id, standardized_col_id: 'medicaid.v1.provider_npi', lob_target_id: 'medicaid.v1.DateOfBirth', status: 'approved', revision_number: 0 }] } });
  expect(invalid.status()).toBe(422);
  await row(page).getByLabel('Standard column A', { exact: true }).selectOption('medicaid.v1.provider_npi');
  await row(page, 'B').getByLabel('Standard column B', { exact: true }).selectOption('medicaid.v1.provider_npi');
  await expect(row(page).getByText('Needs Review', { exact: true })).toBeVisible();
  await row(page).getByRole('button', { name: 'Details A', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Policy details' })).toContainText('duplicate_canonical');
  await capture(page, 'guardrails');
});
