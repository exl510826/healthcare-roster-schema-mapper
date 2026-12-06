import { readFile, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { expect, test } from '@playwright/test';

test('managed catalogue, LOB targets and historical mappings remain consistent', async ({ page, request }) => {
  test.setTimeout(120000);
  const id = `browser.p4.${randomUUID().replaceAll('-', '')}`;
  const target = `${id}.lob`;
  const before = (await (await request.get('/api/catalogue/version')).json()).version_number;
  await page.goto('/#canonical');
  await page.getByLabel('Search catalogue').fill('synthetic.member_id');
  await expect(page.getByText('MEMBER_ID', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'LOB targets', exact: true }).click();
  await page.getByRole('button', { name: 'Add LOB Target', exact: true }).click();
  const lobForm = page.getByRole('form', { name: 'LOB target editor' });
  await lobForm.getByLabel('LOB Target ID', { exact: true }).fill(target);
  await lobForm.getByLabel('LOB Target Name', { exact: true }).fill('Phase 4 Browser LOB');
  await lobForm.getByLabel('LOB', { exact: true }).fill('Demographics');
  await lobForm.getByLabel('Entity').fill('Synthetic');
  await lobForm.getByRole('button', { name: 'Save LOB target', exact: true }).click();
  await expect(lobForm).not.toBeVisible();
  await expect(page.locator('.catalogue-version')).toContainText(`Version ${before + 1}`);
  await page.getByRole('button', { name: 'Standard column definitions', exact: true }).click();
  await page.getByRole('button', { name: 'Add Standard Column', exact: true }).click();
  const form = page.getByRole('form', { name: 'Standard column editor' });
  await form.getByLabel('Standard Column ID', { exact: true }).fill(id);
  await form.getByLabel('standard_target', { exact: true }).fill('PHASE4_BROWSER_MEMBER');
  await form.getByLabel('Domain', { exact: true }).fill('Member');
  await form.getByLabel('Description', { exact: true }).fill('Synthetic browser acceptance definition');
  await form.getByLabel('Business Definition').fill('A synthetic member attribute for testing.');
  await form.getByLabel('Negative keywords (one per line)').fill('termination\neffective');
  await form.getByLabel('Synthetic example values (one per line)').fill('Synthetic Example');
  await form.getByRole('button', { name: 'Add alias or abbreviation' }).click();
  await form.getByLabel('Alias text 1', { exact: true }).fill('phase4 browser alias '+id);
  await form.getByRole('button', { name: 'Add alias or abbreviation' }).click();
  await form.getByLabel('Alias text 2', { exact: true }).fill('P4B');
  await form.getByRole('combobox', { name: 'Alias type 2', exact: true }).selectOption('abbreviation');
  await form.getByRole('checkbox', { name: new RegExp(target) }).check();
  await form.getByRole('button', { name: 'Save canonical', exact: true }).click();
  await expect(form).not.toBeVisible();
  await expect(page.locator('.catalogue-version')).toContainText(`Version ${before + 2}`);
  const originalVersion = await (await request.get('/api/catalogue/version')).json();
  await page.getByLabel('Search catalogue').fill('phase4 browser alias '+id);
  await expect(page.getByRole('button', { name: `Edit ${id}`, exact: true })).toBeVisible();

  const upload = await request.post('/api/files', { multipart: { file: { name: 'phase4_browser.csv', mimeType: 'text/csv', buffer: Buffer.from('Member,Other\nSynthetic,Example\n') } } });
  expect(upload.status()).toBe(201);
  const file = await upload.json(); const sheet = file.sheets[0];
  const scope = `/api/files/${file.source_file_id}/sheets/${sheet.source_sheet_id}`;
  expect((await request.post(`${scope}/extract`, { data: { header_row: 0 } })).status()).toBe(200);
  await page.goto(`/#workspace?file=${file.source_file_id}`);
  await page.getByRole('link', { name: 'Manual Mapping', exact: true }).click();
  await page.getByLabel('Standard column A', { exact: true }).selectOption(id);
  await page.getByLabel('LOB A', { exact: true }).selectOption(target);
  await page.getByRole('button', { name: 'Save mappings', exact: true }).click();
  await expect(page.getByText('Saved mappings. Edited reviewed mappings are returned to Draft.', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save mappings', exact: true })).toBeDisabled();
  const saved = (await (await request.get(`${scope}/mapping`)).json()).decisions[0];
  expect(saved.catalogue_version_id).toBe(originalVersion.catalogue_version_id);

  await page.getByRole('link', { name: 'Standard Columns', exact: true }).click();
  await page.getByLabel('Search catalogue').fill(id);
  await page.getByRole('button', { name: `Edit ${id}`, exact: true }).click();
  await expect(form.getByLabel('Standard Column ID', { exact: true })).toHaveAttribute('readonly', '');
  await form.getByLabel('standard_target', { exact: true }).fill('PHASE4_BROWSER_UPDATED');
  await form.getByRole('button', { name: 'Save canonical', exact: true }).click();
  await expect(form).not.toBeVisible();
  await expect(page.locator('.catalogue-version')).toContainText(`Version ${before + 3}`);
  await mkdir(path.resolve('../.local/cr001-tests/legacy/phase-4'), { recursive: true });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-4/catalogue-management.png'), fullPage: true });
  await page.getByRole('button', { name: `Deactivate ${id}`, exact: true }).click();
  await expect(page.getByRole('button', { name: `Reactivate ${id}`, exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'LOB targets', exact: true }).click();
  await page.getByLabel('Search catalogue').fill(target);
  await page.getByRole('button', { name: `Edit ${target}`, exact: true }).click();
  await expect(lobForm.getByLabel('LOB Target ID', { exact: true })).toHaveAttribute('readonly', '');
  await lobForm.getByLabel('State', { exact: true }).fill('Test');
  await lobForm.getByRole('button', { name: 'Save LOB target', exact: true }).click();
  await expect(lobForm).not.toBeVisible();
  await page.getByRole('button', { name: `Deactivate ${target}`, exact: true }).click();
  await expect(page.getByRole('button', { name: `Reactivate ${target}`, exact: true })).toBeVisible();
  await page.getByRole('button', { name: `Reactivate ${target}`, exact: true }).click();
  await expect(page.getByRole('button', { name: `Deactivate ${target}`, exact: true })).toBeVisible();
  await page.getByRole('button', { name: `Deactivate ${target}`, exact: true }).click();
  await expect(page.getByRole('button', { name: `Reactivate ${target}`, exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Version history', exact: true }).click();
  await expect(page.getByRole('columnheader', { name: 'Snapshot Hash' })).toBeVisible();
  await page.screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-4/version-history.png'), fullPage: false });
  await page.goto(`/#workspace?file=${file.source_file_id}`);
  await page.getByRole('link', { name: 'Manual Mapping', exact: true }).click();
  await expect(page.getByLabel('Standard column A', { exact: true })).toHaveValue(id);
  await expect(page.getByLabel('Standard column A', { exact: true }).locator('option:checked')).toHaveText('PHASE4_BROWSER_MEMBER (inactive)');
  await expect(page.getByLabel('LOB A', { exact: true }).locator('option:checked')).toHaveText('Phase 4 Browser LOB (inactive)');
  await expect(page.getByLabel('Standard column B', { exact: true }).locator(`option[value="${id}"]`)).toHaveCount(0);
  await expect(page.getByLabel('LOB B', { exact: true }).locator(`option[value="${target}"]`)).toHaveCount(0);
  const historical = (await (await request.get(`${scope}/mapping`)).json()).decisions[0];
  expect(historical.catalogue_version_id).toBe(originalVersion.catalogue_version_id);
  expect(historical.standardized_col_name).toBe('PHASE4_BROWSER_MEMBER');
  await page.getByRole('button', { name: 'Details A', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Mapping details', exact: true })).toContainText('PHASE4_BROWSER_MEMBER');
  await page.getByRole('region', { name: 'Manual mapping workspace', exact: true }).screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-4/historical-mapping.png') });
});

test('catalogue CSV and JSON imports are atomic and downloadable', async ({ page, request }) => {
  test.setTimeout(90000);
  const id = `browser.p4.import.${randomUUID().replaceAll('-', '')}`;
  const before = (await (await request.get('/api/catalogue/version')).json()).version_number;
  await page.goto('/#canonical');
  await expect(page.locator('.catalogue-version')).toContainText(`Version ${before}`);
  const fileInput = page.getByLabel('Catalogue file');
  await fileInput.setInputFiles({ name: 'invalid.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify([
    { canonical_id: id, canonical_name: 'INVALID_IMPORT_FIRST', domain: 'Member', data_type: 'string' },
    { canonical_id: id+'.bad', canonical_name: 'INVALID', domain: 'Member', data_type: 'foobar' },
  ])) });
  await page.getByRole('button', { name: 'Import catalogue', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Row 2 data_type');
  expect((await request.get('/api/canonical-columns/'+id)).status()).toBe(404);
  expect((await (await request.get('/api/catalogue/version')).json()).version_number).toBe(before);
  const record = { canonical_id: id, canonical_name: 'PHASE4_IMPORTED', domain: 'Member', data_type: 'string', aliases: ['imported alias'], abbreviations: ['P4I'], valid_lob_target_ids: ['synthetic.demographics'], active: true };
  await fileInput.setInputFiles({ name: 'valid.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify([record])) });
  await page.getByRole('button', { name: 'Import catalogue', exact: true }).click();
  await expect(page.getByText('Catalogue import saved atomically.', { exact: true })).toBeVisible();
  await expect(page.locator('.catalogue-version')).toContainText(`Version ${before + 1}`);
  await page.getByLabel('Search catalogue').fill(id);
  await expect(page.getByText('PHASE4_IMPORTED', { exact: true })).toBeVisible();
  await page.getByLabel('Import format').selectOption('csv');
  await fileInput.setInputFiles({ name: 'valid.csv', mimeType: 'text/csv', buffer: Buffer.from(`canonical_id,canonical_name,domain,data_type,aliases,abbreviations,valid_lob_target_ids,active\n${id},PHASE4_IMPORTED_EDITED,Member,string,alpha|beta,P4I,synthetic.demographics,false\n`) });
  await page.getByRole('button', { name: 'Import catalogue', exact: true }).click();
  await expect(page.locator('.catalogue-version')).toContainText(`Version ${before + 2}`);
  await expect(page.getByText('PHASE4_IMPORTED_EDITED', { exact: true })).toBeVisible();
  for (const kind of ['canonical', 'lob']) {
    if (kind === 'lob') await page.getByRole('button', { name: 'LOB targets', exact: true }).click();
    for (const format of ['csv', 'json']) {
      const pending = page.waitForEvent('download');
      await page.getByRole('button', { name: `Export ${format.toUpperCase()}`, exact: true }).click();
      const download = await pending;
      const content = await readFile((await download.path())!, 'utf8');
      expect(content).toContain(kind === 'canonical' ? 'canonical_id' : 'lob_target_id');
      if (kind === 'canonical' && format === 'json') {
        const exported = JSON.parse(content);
        expect(exported.version_number).toBe(before + 2);
        const imported = exported.canonical_columns.find((row: { canonical_id: string }) => row.canonical_id === id);
        expect(imported.active).toBe(false);
        expect(imported.aliases).toEqual(['alpha', 'beta']);
        expect(imported.valid_lob_target_ids).toEqual(['synthetic.demographics']);
      }
    }
  }
  expect((await (await request.get('/api/catalogue/version')).json()).version_number).toBe(before + 2);
  await page.getByRole('button', { name: 'Standard column definitions', exact: true }).click();
  await page.getByLabel('Search catalogue').fill(id);
  await expect(page.getByText('PHASE4_IMPORTED_EDITED', { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-4/mobile-catalogue.png'), fullPage: true });
});
