import { expect, test } from '@playwright/test';

test('a new Medicare catalogue can be selected for upload after adding its first field', async ({ page }) => {
  const medicaid = { output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V2', source_lob: 'MEDICAID', schema_name: 'Medicaid V2', version: 2, active: true };
  const medicare = { output_schema_id: 'MEDICARE_V1', source_lob: 'MEDICARE', schema_name: 'Medicare Provider Roster', version: 1, active: true };
  let created = false;
  let field: { canonical_id: string; canonical_name: string; lob_target: { lob: string } } | null = null;
  let uploaded = '';
  await page.route('**/api/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    let data: unknown;
    if (path === '/api/health') data = { status: 'ok', database: 'connected' };
    else if (path === '/api/output-schemas' && request.method() === 'POST') {
      expect(request.postDataJSON()).toEqual({ source_lob: 'MEDICARE', schema_name: medicare.schema_name });
      created = true;
      data = medicare;
    } else if (path === '/api/output-schemas') {
      data = created && (field || url.searchParams.get('include_inactive') === 'true') ? [medicaid, medicare] : [medicaid];
    } else if (path === '/api/canonical-columns' && request.method() === 'POST') {
      expect(url.searchParams.get('output_schema_id')).toBe(medicare.output_schema_id);
      field = request.postDataJSON();
      expect(field).toMatchObject({ canonical_name: 'MEDICARE_PTAN', lob_target: { lob: 'MEDICARE', lob_target_name: 'PTAN' } });
      data = {};
    } else if (path === '/api/canonical-columns') {
      data = field && url.searchParams.get('output_schema_id') === medicare.output_schema_id ? [{ ...field, active: true }] : [];
    } else if (path === '/api/semantic/rebuild') data = { status: 'ready' };
    else if (['/api/lob-targets', '/api/catalogue/versions', '/api/sheet-runs/auto-approvals'].includes(path)) data = [];
    else if (path === '/api/catalogue/version') data = {};
    else if (path === '/api/files' && request.method() === 'POST') {
      uploaded = request.postDataBuffer()?.toString() ?? '';
      data = { source_file_id: 'medicare-upload', original_filename: 'MEDICARE_TX_R100_Example_20261206T120000.csv' };
    } else return route.abort();
    await route.fulfill({ json: data });
  });

  await page.goto('/#canonical');
  const scopePicker = page.getByRole('combobox', { name: 'Output format to edit' });
  await expect(scopePicker).toHaveValue(medicaid.output_schema_id);
  await page.getByText('Add a line of business', { exact: true }).click();
  const lob = page.getByRole('combobox', { name: 'Line of business', exact: true });
  await expect(lob.getByRole('option', { name: 'Dental' })).toBeAttached();
  await expect(lob.getByRole('option', { name: 'Other' })).toBeAttached();
  await lob.selectOption('MEDICARE');
  await page.getByRole('button', { name: 'Create output format' }).click();
  await expect(scopePicker).toHaveValue(medicare.output_schema_id);
  await page.getByRole('button', { name: 'Add Standard Column' }).click();
  const form = page.getByRole('form', { name: 'Standard column editor' });
  await expect(form).toContainText(`Adding to ${medicare.schema_name}`);
  for (const [label, value] of [['Standard Column ID', 'medicare.v1.ptan'], ['standard_target', 'MEDICARE_PTAN'], ['Domain', 'Enrollment'],
    ['LOB Target ID', 'medicare.v1.ptan.target'], ['LOB Target Name', 'PTAN'], ['LOB', 'MEDICARE']]) {
    await form.getByRole('textbox', { name: label, exact: true }).fill(value);
  }
  await form.getByRole('button', { name: 'Save Standard Column' }).click();
  await expect(page.getByText('MEDICARE_PTAN', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Process a File', exact: true }).click();
  const uploadFormat = page.getByRole('combobox', { name: 'Output format' });
  await expect(uploadFormat.getByRole('option', { name: medicare.schema_name })).toBeAttached();
  await uploadFormat.selectOption(medicare.output_schema_id);
  await page.getByLabel('Review all headers before starting mapping').check();
  await page.getByLabel('Roster file').setInputFiles({ name: 'medicare.csv', mimeType: 'text/csv', buffer: Buffer.from('Enrollment Code\n000123\n') });
  await expect(page.getByRole('link', { name: 'Review uploaded headers' })).toBeVisible();
  expect(uploaded).toMatch(/name="output_schema_id"\r?\n\r?\nMEDICARE_V1/);
});
