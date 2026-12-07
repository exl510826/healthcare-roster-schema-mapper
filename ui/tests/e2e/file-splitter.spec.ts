import { useManualUpload } from './manualUpload';
import { expect, test } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import path from 'node:path';

test.beforeEach(async ({ request }) => {
  const health = await request.get('/api/health');
  expect(health.headers()['x-mapper-test-database']).toBe('agent_parser_cr001_test');
});

test('show split and complexity results without actions', async ({ page, request }) => {
  test.setTimeout(120000);
  const workbook = readFileSync(path.resolve('../backend/tests/fixtures/multiple_sheets.xlsx'));
  await page.goto('/#workspace');
  await page.getByRole('combobox', { name: 'Output format', exact: true }).selectOption('');
  await useManualUpload(page);
  const input = {
    name: `SyntheticSplitter-${randomUUID()}.xlsx`,
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: workbook,
  };
  const upload = () => page.waitForResponse(response => response.url().endsWith('/api/files') && response.request().method() === 'POST');
  const first = upload();
  await page.getByLabel('Roster file').setInputFiles(input);
  const file = await (await first).json();
  const stage = page.getByRole('region', { name: 'Validate and Split' });
  await expect(stage.getByText(/Created 2 workbooks/)).toBeVisible();
  await expect(stage.getByText('Sheets excluded from mapping (2)')).toBeVisible();
  await expect(stage.getByText('Hidden · Hidden sheet')).toBeVisible();
  await expect(stage.getByText('Empty · Empty sheet')).toBeVisible();
  const child = stage.getByRole('listitem').filter({ hasText: /-Roster\.xlsx/ });
  await expect(child.getByText('Data sheets (1)', { exact: true })).toBeVisible();
  await expect(child.getByText('Roster', { exact: true })).toBeVisible();
  await expect(stage.getByRole('link').or(stage.getByRole('button'))).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Select a File to Map' }).getByRole('checkbox')).toHaveCount(0);
  const manifestPath = `/api/files/splits/${file.split.split_id}`;
  const manifest = await request.get(manifestPath);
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
  await expect(complexity.getByRole('link').or(complexity.getByRole('button'))).toHaveCount(0);
  await expect(ready).toContainText('Layout v1');
  const outputPath = `${manifestPath}/outputs/${outputs[1].source_file_id}`;
  expect((await request.get(`${outputPath}/download`)).ok()).toBeTruthy();
  const header = await request.get(`${outputPath}/complexity/header`);
  expect(header.ok()).toBeTruthy();
  expect((await header.json()).header_info.header_version).toBe(1);
  const repeatedUpload = upload();
  await page.getByLabel('Roster file').setInputFiles(input);
  const repeated = await (await repeatedUpload).json();
  expect(repeated.split.outputs[1].complexity.header_version_status).toBe('EXISTING');
  await expect(ready).toContainText('Reused layout');
});

test('CSV passes through and corrupt Excel shows validation feedback', async ({ page }) => {
  await page.goto('/#workspace');
  await page.getByRole('combobox', { name: 'Output format', exact: true }).selectOption('');
  await useManualUpload(page);
  await page.getByLabel('Roster file').setInputFiles({
    name: 'SyntheticSplitter.csv', mimeType: 'text/csv', buffer: Buffer.from('NPI\n0123456789\n'),
  });
  const stage = page.getByRole('region', { name: 'Validate and Split' });
  const complexity = page.getByRole('region', { name: 'Complexity Processing' });
  await expect(complexity.getByRole('status')).toContainText('1 ready for header review');
  await page.getByLabel('Roster file').setInputFiles({
    name: 'corrupt.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: Buffer.from('This is not an Excel workbook.'),
  });
  await expect(stage.getByRole('alert')).toContainText(/corrupt|workbook|xlsx/i);
  await expect(complexity.getByRole('status')).toHaveCount(0);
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
  await expect(complexity.getByText('Transformed workbook created', { exact: true })).toBeVisible();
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
  await page.reload();
  await expect(page.getByLabel('Roster file')).toHaveValue('');
  await expect(page.getByText('Split workbooks appear here after upload.')).toBeVisible();
  await expect(complexity.getByText('Files ready for header review appear here.')).toBeVisible();
  await expect(stage).toHaveCount(0);
  await expect(page.locator('.process-step-arrow')).toHaveCount(0);
});
