import { randomUUID } from 'node:crypto';
import { mkdir } from 'node:fs/promises';
import path from 'node:path';
import { expect, test } from '@playwright/test';
import type { APIRequestContext, Page } from '@playwright/test';

test.setTimeout(90000);
test.afterAll(async ({ request }) => { expect((await request.post('/api/__phase9/restore')).status()).toBe(200); });
const row = (page: Page, letter = 'A') => page.getByRole('row', { name: `Mapping column ${letter}`, exact: true });
async function open(page: Page, request: APIRequestContext, count = 1, sample = 'SYNTHETIC') {
  const fileResponse = await request.post('/api/files', { multipart: { file: { name: `MEDICAID_TX_R${randomUUID().replaceAll('-', '')}_Example_20261017T120000.csv`, mimeType: 'text/csv', buffer: Buffer.from(Array.from({ length: count }, () => `phase9 ${randomUUID()}`).join(',') + '\n' + Array(count).fill(sample).join(',') + '\n') } } });
  expect(fileResponse.status()).toBe(201); const file = await fileResponse.json();
  const scope = `/api/files/${file.source_file_id}/sheets/${file.sheets[0].source_sheet_id}`;
  const extracted = await request.post(scope + '/extract', { data: { header_row: 0 } }); expect(extracted.status()).toBe(200);
  await page.goto(`/#workspace?file=${file.source_file_id}`); await page.getByRole('link', { name: 'Manual Mapping', exact: true }).click();
  await expect(page.getByText('Saved state loaded', { exact: true })).toBeVisible();
  return { scope, headers: (await extracted.json()).headers };
}
async function save(page: Page, request: APIRequestContext, scope: string) {
  const pending = page.waitForResponse(response => new URL(response.url()).pathname.endsWith(scope + '/mapping') && response.request().method() === 'PUT');
  await page.getByRole('button', { name: 'Save mappings', exact: true }).click(); expect((await pending).status()).toBe(200);
  await expect(page.getByText('Saved mappings. Edited reviewed mappings are returned to Draft.', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save mappings', exact: true })).toBeDisabled();
  return (await (await request.get(scope + '/mapping')).json()).decisions;
}
async function capture(page: Page, name: string) {
  const directory = path.resolve('../.local/cr001-tests/legacy/phase-9'); await mkdir(directory, { recursive: true });
  await page.getByRole('region', { name: 'Manual mapping workspace', exact: true }).screenshot({ path: path.join(directory, name + '.png'), animations: 'disabled' });
}

test('eligible proposal still requires human bulk approval and retains policy evidence', async ({ page, request }) => {
  const { scope } = await open(page, request);
  await page.getByRole('button', { name: 'Retrieve semantic candidates', exact: true }).click();
  await expect(row(page).getByRole('button', { name: 'Get AI recommendation', exact: true })).toBeVisible();
  await row(page).getByRole('button', { name: 'Get AI recommendation', exact: true }).click();
  await row(page).getByRole('button', { name: 'Accept JEV recommendation', exact: true }).click();
  await expect(row(page).getByText('Eligible', { exact: true })).toBeVisible();
  expect((await (await request.get(scope + '/mapping')).json()).decisions).toEqual([]);
  await row(page).getByLabel('Select mapping A').check(); await page.getByRole('button', { name: 'Approve selected', exact: true }).click();
  const saved = (await save(page, request, scope))[0]; expect(saved.status).toBe('approved'); expect(saved.provenance_json.governance.policy_outcome).toBe('eligible'); expect(saved.provenance_json.governance.calibrated_confidence).toBe(1);
  await row(page).getByRole('button', { name: 'Details A', exact: true }).click(); await expect(page.getByRole('region', { name: 'Policy details' })).toContainText(saved.provenance_json.governance.policy_version_id); await capture(page, 'eligible');
});

test('duplicate and uncalibrated rows require individual review and support audited soft override', async ({ page, request }) => {
  const { scope } = await open(page, request, 2);
  for (const letter of ['A', 'B']) await row(page, letter).getByLabel(`Standard column ${letter}`, { exact: true }).selectOption('synthetic.member_first_name');
  await expect(row(page).getByText('Needs Review', { exact: true })).toBeVisible(); await expect(row(page).getByLabel('Select mapping A')).toBeDisabled();
  await page.getByLabel('Status filter').selectOption('needs_review'); await expect(row(page, 'B')).toBeVisible();
  await row(page).getByRole('button', { name: 'Details A', exact: true }).click();
  const details = page.getByRole('region', { name: 'Policy details' }); await expect(details).toContainText('duplicate_canonical'); await expect(details.getByRole('button', { name: 'Apply rule override' })).toBeDisabled();
  await details.getByLabel('Override rule').selectOption('duplicate_canonical'); await details.getByLabel('Override reason').fill('Reviewed legitimate alternate first-name fields'); await details.getByRole('button', { name: 'Apply rule override' }).click();
  await expect(row(page).getByRole('button', { name: 'Approve A', exact: true })).toBeEnabled(); await capture(page, 'needs-review');
  await row(page).getByRole('button', { name: 'Approve A', exact: true }).click();
  const saved = await save(page, request, scope); expect(saved[0].status).toBe('approved'); expect(saved[1].status).toBe('draft');
  const audit = await (await request.get(`/api/mapping-history/${saved[0].mapping_decision_id}/events`)).json(); expect(audit.items.some((item: { event_type: string }) => item.event_type === 'mapping_rule_overridden')).toBe(true);
});

test('hard datatype block prevents approval until human correction', async ({ page, request }) => {
  const { scope } = await open(page, request, 1, 'true');
  await row(page).getByLabel('Standard column A', { exact: true }).selectOption('synthetic.member_date_of_birth');
  await expect(row(page).getByText('Blocked', { exact: true })).toBeVisible(); await expect(row(page).getByRole('button', { name: 'Approve A', exact: true })).toBeDisabled();
  await page.getByLabel('Status filter').selectOption('blocked'); await expect(row(page)).toBeVisible(); await capture(page, 'blocked');
  await page.getByLabel('Status filter').selectOption('all'); await row(page).getByLabel('Standard column A', { exact: true }).selectOption('synthetic.member_id');
  await expect(row(page).getByText('Needs Review', { exact: true })).toBeVisible(); await row(page).getByRole('button', { name: 'Approve A', exact: true }).click(); expect((await save(page, request, scope))[0].status).toBe('approved');
});

test('allowed LOB alternative remains editable and is recorded', async ({ page, request }) => {
  const { scope } = await open(page, request);
  await row(page).getByLabel('Standard column A', { exact: true }).selectOption('synthetic.member_id'); await expect(row(page).getByLabel('LOB A', { exact: true })).toHaveValue('synthetic.demographics');
  // Empty applicability preserves Phase 4 unrestricted semantics; active Provider is allowed.
  const targets = await (await request.get('/api/lob-targets')).json(); const alternate = targets.find((item: { lob_target_id: string }) => item.lob_target_id !== 'synthetic.demographics' && !(item as { output_schema_id?: string }).output_schema_id); expect(alternate).toBeTruthy();
  await row(page).getByLabel('LOB A', { exact: true }).selectOption(alternate.lob_target_id);
  const saved = (await save(page, request, scope))[0]; expect(saved.lob_target_id).toBe(alternate.lob_target_id); expect(saved.provenance_json.lob_selection.human_override).toBe(true); expect(saved.provenance_json.governance.policy_outcome).not.toBe('blocked'); await capture(page, 'lob-alternative');
});

test('new policy version leaves historical evaluation unchanged', async ({ page, request }) => {
  const { scope } = await open(page, request); await row(page).getByLabel('Standard column A', { exact: true }).selectOption('synthetic.member_id'); const saved = (await save(page, request, scope))[0];
  const old = saved.provenance_json.governance.policy_version_id;
  const switched = await (await request.post('/api/__phase9/policy-switch')).json(); expect(switched.policy_version_id).not.toBe(old);
  expect((await (await request.get(scope + '/mapping')).json()).decisions[0].provenance_json.governance.policy_version_id).toBe(old);
  const mappingUrl = page.url();
  await page.reload(); await page.goto(mappingUrl);
  await row(page).getByRole('button', { name: 'Details A', exact: true }).click(); await expect(page.getByRole('region', { name: 'Policy details' })).toContainText(switched.policy_version_id); await capture(page, 'policy-version');
});
