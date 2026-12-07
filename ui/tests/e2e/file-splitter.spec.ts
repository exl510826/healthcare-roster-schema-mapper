import { expect, test } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import path from 'node:path';

test.beforeEach(async ({ request }) => {
  const health = await request.get('/api/health');
  expect(health.headers()['x-mapper-test-database']).toBe('agent_parser_cr001_test');
});

test('split, download and confirm child headers in the browser', async ({ page, request }) => {
  const workbook = readFileSync(path.resolve('../backend/tests/fixtures/multiple_sheets.xlsx'));
  await page.goto('/#workspace');
  await page.getByRole('combobox', { name: 'Output format', exact: true }).selectOption('');
  await page.getByLabel('Review all headers before starting mapping').check();
  const input = {
    name: `SyntheticSplitter-${randomUUID()}.xlsx`,
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: workbook,
  };
  await page.getByLabel('Roster file').setInputFiles(input);
  const stage = page.getByRole('region', { name: 'Validate and Split' });
  await expect(stage.getByText(/Created 2 workbooks/)).toBeVisible();
  await stage.getByText('Sheets excluded from mapping (2)').click();
  await expect(stage.getByText('Hidden · Hidden sheet')).toBeVisible();
  await expect(stage.getByText('Empty · Empty sheet')).toBeVisible();
  const child = stage.getByRole('listitem').filter({ hasText: /-Roster\.xlsx/ });
  await expect(child.getByText('Data sheets (1)', { exact: true })).toBeVisible();
  await expect(child.getByText('Roster', { exact: true })).toBeVisible();
  const link = child.getByRole('link', { name: 'Download workbook' });
  const [download] = await Promise.all([page.waitForEvent('download'), link.click()]);
  expect(download.suggestedFilename()).toMatch(/-Roster\.xlsx$/);
  const downloadPath = (await link.getAttribute('href'))!;
  const manifest = await request.get(downloadPath.split('/outputs/')[0]);
  expect(manifest.ok()).toBeTruthy();
  const outputs = (await manifest.json()).outputs;
  expect(outputs.map((item: { sheet_names: string[] }) => item.sheet_names))
    .toEqual([['Overview'], ['Roster']]);
  expect(outputs.map((item: { complexity: { state: string } }) => item.complexity.state))
    .toEqual(['failed', 'ready']);
  const complexity = page.getByRole('region', { name: 'Complexity Processing' });
  await expect(complexity.getByRole('status')).toHaveText('1 ready for header review · 0 held · 1 failed');
  const ready = complexity.getByRole('listitem').filter({ hasText: /-Roster\.xlsx/ });
  const failed = complexity.getByRole('listitem').filter({ hasText: /-Overview\.xlsx/ });
  await expect(failed.getByRole('alert')).toContainText('No data sheets');
  await expect(failed.getByRole('link', { name: 'Review headers' })).toHaveCount(0);
  const headerLink = await ready.getByRole('link', { name: 'Download layout v1 JSON' }).getAttribute('href');
  const header = await request.get(headerLink!);
  expect(header.ok()).toBeTruthy();
  expect((await header.json()).header_info.header_version).toBe(1);
  await page.getByLabel('Roster file').setInputFiles(input);
  const repeatedDownload = await page.getByRole('region', { name: 'Validate and Split' })
    .getByRole('listitem').filter({ hasText: /-Roster\.xlsx/ })
    .getByRole('link', { name: 'Download workbook' }).getAttribute('href');
  const repeated = await request.get(repeatedDownload!.split('/outputs/')[0]);
  expect((await repeated.json()).outputs[1].complexity.header_version_status).toBe('EXISTING');
  await ready.getByRole('link', { name: 'Review headers' }).click();
  await expect(page.getByRole('heading', { name: 'Row preview · Roster' })).toBeVisible();
  await page.getByLabel('Header row (starts at 1)').fill('4');
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await page.getByRole('button', { name: 'Save Header', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Go to Mapping' })).toBeVisible();
});

test('CSV passes through and corrupt Excel shows validation feedback', async ({ page }) => {
  await page.goto('/#workspace');
  await page.getByRole('combobox', { name: 'Output format', exact: true }).selectOption('');
  await page.getByLabel('Review all headers before starting mapping').check();
  await page.getByLabel('Roster file').setInputFiles({
    name: 'SyntheticSplitter.csv', mimeType: 'text/csv', buffer: Buffer.from('NPI\n0123456789\n'),
  });
  const stage = page.getByRole('region', { name: 'Validate and Split' });
  const complexity = page.getByRole('region', { name: 'Complexity Processing' });
  await expect(complexity.getByRole('link', { name: 'Review uploaded headers' })).toBeVisible();
  await page.getByLabel('Roster file').setInputFiles(path.resolve('../backend/tests/fixtures/corrupt.xlsx'));
  await expect(stage.getByRole('alert')).toContainText(/corrupt|workbook|xlsx/i);
  await expect(complexity.getByRole('link', { name: 'Review uploaded headers' })).toHaveCount(0);
});

test('an ALL upload processes all ready child sheets and resumes an uncertain header after review', async ({ page, request }) => {
  test.setTimeout(180000);
  const workbook = execFileSync(path.resolve('../backend/.venv/Scripts/python.exe'), ['-c', `
import io
import sys
from openpyxl import Workbook

book = Workbook()
book.active.title = 'CONTROL'
book.active.append(['Synthetic test'])
columns = ['NPI', 'First Name', 'Last Name', 'Address Line 1', 'City', 'State', 'Zip Code', 'Provider Phone']
for name in ('ADDS', 'Add Facility', 'TERMS', 'CHANGES', 'FULL'):
    sheet = book.create_sheet(name)
    if name in ('ADDS', 'TERMS'):
        sheet.append(['Instructions for the synthetic roster'])
    sheet.append(columns if name != 'CHANGES' else ['Aaa', 'Bbb', 'Ccc', 'Ddd', 'Eee', 'Fff', 'Ggg', 'Hhh'])
    sheet.append(['0123456789', 'Ada', 'Example', '111 Main Street', 'Austin', 'TX', '01234', '5125550101'])
    sheet.append(['0123456790', 'Asha', 'Sample', '222 Oak Street', 'Dallas', 'TX', '02345', '5125550102'])
output = io.BytesIO()
book.save(output)
sys.stdout.buffer.write(output.getvalue())
`]);
  await page.goto('/#workspace');
  await page.getByRole('combobox', { name: 'Output format', exact: true })
    .selectOption('MEDICAID_PROVIDER_DEMOGRAPHICS_V2');
  await page.getByLabel('Roster file').setInputFiles({
    name: `MDCD_TX_DLG_192_Example${randomUUID().slice(0, 8)}_ALL_123456_20261207.xlsx`,
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: workbook,
  });
  await expect(page.getByRole('region', { name: 'Validate and Split' })
    .getByText(/Created 4 workbooks/)).toBeVisible();
  const complexity = page.getByRole('region', { name: 'Complexity Processing' });
  await expect(complexity.getByRole('link', { name: 'Download transformed workbook' })).toBeVisible();
  await expect(complexity.getByText('MEDIUM · Held for review', { exact: true })).toBeVisible();
  const stage = page.getByRole('region', { name: 'Header Detection and Mapping' });
  const sheet = (name: string) => stage.getByRole('listitem').filter({
    has: page.getByText(name, { exact: true }),
  });
  await expect(sheet('ADDS')).toContainText('Detected row 1');
  await expect(sheet('ADDS')).toContainText('Mapping draft ready', { timeout: 45000 });
  await expect(sheet('Facility after transform')).toContainText('Mapping draft ready', { timeout: 45000 });
  await expect(sheet('TERMS')).toContainText('Detected row 2');
  await expect(sheet('TERMS')).toContainText('Mapping draft ready', { timeout: 45000 });
  await expect(sheet('CHANGES')).toContainText('Header review required');
  await expect(stage.getByRole('listitem')).toHaveCount(4);
  await expect(sheet('CHANGES').getByRole('link', { name: 'Review mapping' })).toHaveCount(0);
  for (const name of ['ADDS', 'Facility after transform', 'TERMS']) {
    const href = (await sheet(name).getByRole('link', { name: 'Review mapping' }).getAttribute('href'))!;
    const runId = new URLSearchParams(href.split('?')[1]).get('run');
    const run = await (await request.get(`/api/sheet-runs/${runId}`)).json();
    expect(run.status).toBe('draft');
    expect(run.metrics.processed).toBe(8);
    expect(run.approved_snapshot).toBeNull();
  }
  await sheet('CHANGES').getByRole('link', { name: 'Review headers' }).click();
  await page.getByLabel('Header row (starts at 1)').fill('1');
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await page.getByRole('button', { name: 'Save Header', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Go to Mapping' })).toBeVisible();
  await page.getByRole('link', { name: 'Process a File', exact: true }).click();
  await expect(sheet('CHANGES')).toContainText('Mapping draft ready', { timeout: 45000 });
  await expect(stage.getByRole('status')).toHaveText('4 of 4 mapping runs complete');
});
