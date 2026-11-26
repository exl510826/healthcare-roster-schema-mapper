import { expect, test } from '@playwright/test';
import type { APIRequestContext } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import fs from 'node:fs/promises';

const schema = 'MEDICAID_PROVIDER_DEMOGRAPHICS_V2';
async function upload(request: APIRequestContext, content: string | Buffer, extension = 'csv') {
  expect((await request.get('/api/health')).headers()['x-mapper-test-database']).toBe('agent_parser_cr001_test');
  const filename = `MEDICAID_TX_${randomUUID().slice(0, 8)}_HeaderScoreTest_20261020T120000.${extension}`;
  const response = await request.post('/api/files', { multipart: {
    output_schema_id: schema,
    file: { name: filename, mimeType: extension === 'csv' ? 'text/csv' : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: Buffer.from(content) },
  } });
  expect(response.status()).toBe(201);
  const file = await response.json();
  await fs.mkdir('../.local/header-detection', { recursive: true });
  await fs.appendFile('../.local/header-detection/test-file-ids.jsonl', JSON.stringify({ id: file.source_file_id, filename }) + '\n');
  return { file, root: `/api/files/${file.source_file_id}/sheets/${file.sheets[0].source_sheet_id}` };
}
const route = (file: { source_file_id: string; sheets: { source_sheet_id: string }[] }) =>
  `/#header-history?view=headers&file=${file.source_file_id}&sheet=${file.sheets[0].source_sheet_id}`;

test('the row preview scrolls from the preamble through repeated headers without changing selection or scoring', async ({ page, request }) => {
  const labels = 'NPI,Medicaid ID,SSN,Language 1';
  const record = '0123456789,000123,000-00-0000,English';
  const rows = Array.from({ length: 47 }, (_, index) =>
    index === 0 ? 'Provider roster' : index === 7 || index === 36 ? labels
      : index >= 8 && index !== 22 ? record : '');
  const item = await upload(request, rows.join('\n'));
  const original = await (await request.get(item.root + '/preview')).json();
  expect(original.suggested_header_row).toBe(7);
  await page.goto(route(item.file));
  await expect(page.getByText('Suggested header: row 8.', { exact: true })).toBeVisible();
  const viewport = page.getByRole('region', { name: 'Scrollable worksheet rows' });
  const input = page.getByLabel('Header row (starts at 1)');
  const originalSelection = await input.inputValue();
  await expect(viewport.getByRole('button', { name: 'Select row 1', exact: true })).toBeVisible();
  await expect(viewport.getByRole('button', { name: 'Select row 9', exact: true })).toBeAttached();
  for (const last of [18, 27, 36, 45, 47]) {
    await viewport.evaluate(el => { el.scrollTop = el.scrollHeight; });
    await expect(viewport.getByRole('button', { name: `Select row ${last}`, exact: true })).toBeAttached();
  }
  expect(await viewport.locator('tbody tr').count()).toBe(rows.length);
  await expect(viewport.getByRole('row', { name: /Select row 23/ })).toContainText('—');
  await expect(input).toHaveValue(originalSelection);
  await viewport.getByRole('button', { name: 'Select row 37', exact: true }).click();
  await expect(input).toHaveValue('37');
  await page.getByRole('button', { name: 'Preview selected row' }).click();
  await expect(page.getByText('Suggested header: row 8.', { exact: true })).toBeVisible();
  await expect(viewport.getByRole('button', { name: 'Select row 37', exact: true })).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: 'Load earlier rows', exact: true }).click();
  await expect(viewport.getByRole('button', { name: 'Select row 25', exact: true })).toBeAttached();
  await expect(input).toHaveValue('37');
  const unchanged = await (await request.get(item.root + '/preview')).json();
  expect(unchanged.candidate_scores).toEqual(original.candidate_scores);
});

test('mixed scalar/vector CSV suggests row one, explains it and preserves confirmed reuse', async ({ page, request }) => {
  const content = await fs.readFile('../docs/examples/vector-fields/MEDICAID_TX_RMIXVEC01_ExampleClinic_20261020T100000.csv', 'utf8');
  const item = await upload(request, content);
  const preview = await (await request.get(item.root + '/preview')).json();
  expect(preview.suggested_header_row).toBe(0);
  expect(preview.detection_status).toBe('confident');
  expect(preview.candidate_scores[0].score).toBe(0.9083);
  await page.goto(route(item.file));
  await expect(page.getByText('Suggested header: row 1.', { exact: true })).toBeVisible();
  await expect(page.getByLabel('Header row (starts at 1)')).toHaveValue('1');
  await page.getByText('Header detection scores and reasons', { exact: true }).click();
  await expect(page.getByText('4 numbered column labels recognized.', { exact: true })).toBeVisible();
  await expect(page.getByText(/They are not probabilities/)).toBeVisible();
  await page.screenshot({ path: '../.local/header-detection/header-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1)).toBeTruthy();
  await expect(page.getByText('4 numbered column labels recognized.', { exact: true })).toBeVisible();
  await page.screenshot({ path: '../.local/header-detection/header-mobile.png', fullPage: true });
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Save Header', exact: true })).toBeEnabled();
  const headers = await (await request.get(item.root + '/headers')).json();
  expect(headers).toHaveLength(12);
  expect(headers[11].raw_header).toBe('Language_42');
  expect(headers[0].sample_values[0]).toBe('0123456789');
  await page.getByRole('button', { name: 'Save Header', exact: true }).click();
  await expect.poll(async () => (await (await request.get(item.root + '/workflow')).json()).header_status).toBe('headers_saved');
  const saved = await (await request.get(item.root + '/preview')).json();
  expect(saved.suggestion_source).toBe('confirmed_header');
  expect(saved.candidate_scores).toEqual([]);
});

test('healthcare instructions do not outrank real labels after a preamble', async ({ page, request }) => {
  const item = await upload(request, 'Medicaid Provider Roster\n\nInstructions: provide NPI and SSN below\nNPI,Medicaid ID,SSN,Language 1\n0123456789,000123,000-00-0000,English\n0234567890,000456,000-00-0001,Hindi\n');
  await page.goto(route(item.file));
  await expect(page.getByText('Suggested header: row 4.', { exact: true })).toBeVisible();
  await expect(page.getByLabel('Header row (starts at 1)')).toHaveValue('4');
  await page.getByText('Header detection scores and reasons', { exact: true }).click();
  await expect(page.getByText('4 of 4 filled cells match known column labels.')).toBeVisible();
});

test('ambiguous all-text input preselects a suggestion and accepts a reviewer override', async ({ page, request }) => {
  const item = await upload(request, 'One,Two\nThree,Four\n');
  const preview = await (await request.get(item.root + '/preview')).json();
  await page.goto(route(item.file));
  await expect(page.getByText(/Ambiguous suggestion/)).toBeVisible();
  await expect(page.getByLabel('Header row (starts at 1)')).toHaveValue(String(preview.suggested_header_row + 1));
  await expect(page.getByRole('button', { name: 'Extract Headers', exact: true })).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Save Header', exact: true })).toBeDisabled();
  expect((await (await request.get(item.root + '/workflow')).json()).header_status).toBe('pending');
  await page.getByRole('button', { name: 'Select row 2', exact: true }).click();
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Save Header', exact: true })).toBeEnabled();
  const headers = await (await request.get(item.root + '/headers')).json();
  expect(headers.map((h: { raw_header: string }) => h.raw_header)).toEqual(['Three', 'Four']);
});

test('repeated and blank headers stay separate during extraction', async ({ page, request }) => {
  const item = await upload(request, 'NPI,Address,Address,,DOB\n0123456789,Road A,Suite 1,,1980-01-01\n0234567890,Road B,Suite 2,,1981-01-01\n');
  await page.goto(route(item.file));
  await expect(page.getByText('Suggested header: row 1.', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Save Header', exact: true })).toBeEnabled();
  const headers = await (await request.get(item.root + '/headers')).json();
  expect(headers.map((h: { raw_header: string }) => h.raw_header)).toEqual(['NPI', 'Address', 'Address', '', 'DOB']);
  expect(new Set(headers.map((h: { source_header_id: string }) => h.source_header_id)).size).toBe(5);
});

test('Excel preamble selects row four and allows a deliberate override', async ({ page, request }) => {
  const item = await upload(request, await fs.readFile('../backend/tests/fixtures/header_on_row_4.xlsx'), 'xlsx');
  await page.goto(route(item.file));
  await expect(page.getByText('Suggested header: row 4.', { exact: true })).toBeVisible();
  await expect(page.getByLabel('Header row (starts at 1)')).toHaveValue('4');
  await page.getByRole('button', { name: 'Select row 1', exact: true }).click();
  await expect(page.getByLabel('Header row (starts at 1)')).toHaveValue('1');
  await page.getByRole('button', { name: 'Use suggested row', exact: true }).click();
  await expect(page.getByLabel('Header row (starts at 1)')).toHaveValue('4');
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Save Header', exact: true })).toBeEnabled();
  expect(await (await request.get(item.root + '/headers')).json()).toHaveLength(3);
});

test('long descriptive headers on row four outrank provider data and keep line breaks', async ({ page, request }) => {
  const descriptiveHeaders = JSON.parse(await fs.readFile('../backend/tests/fixtures/descriptive_headers.json', 'utf8')) as string[];
  const record = ['0000000001', 'DemoFirst', 'DemoLast', 'TEST-MCD-001', 'Test Road', 'Test City',
    'TX', '00001', '207Q00000X', '2020-01-01', '2027-01-01', 'Yes',
    'demo@example.test', 'TEST-BATCH', '(555) 010-0101', '1980-01-01'];
  const csvRow = (values: string[]) => values.map(value => `"${value.replaceAll('"', '""')}"`).join(',');
  const content = ['Synthetic descriptive roster', 'Instructions: provide NPI and Medicaid ID below', '',
    csvRow(descriptiveHeaders), csvRow(record), csvRow(record), csvRow(record)].join('\n');
  const item = await upload(request, content);
  const preview = await (await request.get(item.root + '/preview')).json();
  expect(preview.scoring_version).toBe('header-evidence-v3');
  expect(preview.detection_status).toBe('confident');
  expect(preview.suggested_header_row).toBe(3);
  await page.goto(route(item.file));
  await expect(page.getByText('Suggested header: row 4.', { exact: true })).toBeVisible();
  await page.getByText('Header detection scores and reasons', { exact: true }).click();
  await expect(page.getByText('14 long field descriptions recognized as labels.')).toBeVisible();
  await page.screenshot({ path: '../.local/header-long-labels/header-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1)).toBeTruthy();
  await page.screenshot({ path: '../.local/header-long-labels/header-mobile.png', fullPage: true });
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Save Header', exact: true })).toBeEnabled();
  const headers = await (await request.get(item.root + '/headers')).json();
  expect(headers.map((h: { raw_header: string }) => h.raw_header)).toEqual(descriptiveHeaders);
  expect(headers[0].sample_values[0]).toBe('0000000001');
});
