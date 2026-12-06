import { readFile, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { expect, test } from '@playwright/test';
test.use({ actionTimeout: 15000 });

test('history timelines, individual reviews, exports and preserved extraction work in the browser', async ({ page, request }) => {
  test.setTimeout(120000);
  const filename = `phase5_browser_${randomUUID()}.xlsx`;
  const uploaded = await request.post('/api/files', { multipart: { file: { name: filename, mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: await readFile(path.resolve('../backend/tests/fixtures/phase9_regression_history.xlsx')) } } });
  expect(uploaded.status()).toBe(201);
  const file = await uploaded.json(); const sheet = file.sheets.find((item: { sheet_name: string }) => item.sheet_name === 'Roster');
  const scope = `/api/files/${file.source_file_id}/sheets/${sheet.source_sheet_id}`;
  expect((await request.post(`${scope}/extract`, { data: { header_row: 3 } })).status()).toBe(200);
  await page.goto(`/#workspace?file=${file.source_file_id}`);
  await page.getByRole('link', { name: 'Manual Mapping', exact: true }).click();
  const mapping = page.getByRole('region', { name: 'Manual mapping workspace', exact: true });
  const row = (letter: string) => mapping.getByRole('row', { name: `Mapping column ${letter}`, exact: true });
  const save = async () => {
    const response = page.waitForResponse(response => new URL(response.url()).pathname.endsWith(`${scope}/mapping`) && response.request().method() === 'PUT');
    await mapping.getByRole('button', { name: 'Save mappings', exact: true }).click();
    expect((await response).status()).toBe(200);
    await expect(mapping.getByText('Saved mappings. Edited reviewed mappings are returned to Draft.')).toBeVisible();
    await expect(mapping.getByRole('button', { name: 'Save mappings', exact: true })).toBeDisabled();
  };
  for (const letter of ['A', 'B', 'C']) {
    await row(letter).getByLabel(`Standard column ${letter}`, { exact: true }).selectOption('synthetic.member_id');
    await row(letter).getByLabel(`LOB ${letter}`, { exact: true }).selectOption('synthetic.demographics');
  }
  await row('D').getByLabel('Standard column D', { exact: true }).selectOption('NO_VALID_MAPPING');
  await save();
  await row('A').getByRole('button', { name: 'Approve A', exact: true }).click(); await save();
  for (const letter of ['B', 'C']) { await expect(row(letter).getByLabel(`Select mapping ${letter}`, { exact: true })).toBeDisabled(); await row(letter).getByRole('button', { name: `Approve ${letter}`, exact: true }).click(); await save(); }
  const decisions = (await (await request.get(`${scope}/mapping`)).json()).decisions;
  const a = decisions[0]; const b = decisions[1]; const c = decisions[2];
  expect(a.revision_number).toBe(2);
  expect(decisions[3].reviewed_at).toBeTruthy();
  const bEvents = (await (await request.get(`/api/mapping-history/${b.mapping_decision_id}/events`)).json()).items;
  const cEvents = (await (await request.get(`/api/mapping-history/${c.mapping_decision_id}/events`)).json()).items;
  expect(bEvents.at(-1).operation_id).not.toBe(cEvents.at(-1).operation_id);
  expect(bEvents.at(-1).event_type).toBe('mapping_approved');

  await page.getByRole('link', { name: 'Mapping History', exact: true }).click();
  await page.getByLabel('Filename filter').fill(filename);
  await page.getByRole('button', { name: `View history ${a.mapping_decision_id}`, exact: true }).click();
  const details = page.getByRole('region', { name: 'Mapping history details', exact: true });
  await expect(details.getByText('Mapping Created', { exact: true })).toBeVisible();
  await expect(details.getByText('Mapping Approved', { exact: true })).toBeVisible();
  await expect(details.getByRole('cell', { name: 'draft', exact: true }).first()).toBeVisible();
  await expect(details.getByRole('cell', { name: 'approved', exact: true })).toBeVisible();
  await mkdir(path.resolve('../.local/cr001-tests/legacy/phase-5'), { recursive: true });
  await details.screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-5/revision-timeline.png') });
  await page.getByRole('button', { name: `View history ${b.mapping_decision_id}`, exact: true }).click();
  await expect(details.getByText(/Grouped operation/).last()).toContainText('submitted mappings');
  await details.screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-5/bulk-approval.png') });

  await page.goto(`/#workspace?file=${file.source_file_id}`);
  await page.getByRole('link', { name: 'Manual Mapping', exact: true }).click();
  await row('A').getByLabel('Standard column A', { exact: true }).selectOption('synthetic.member_first_name');
  await save();
  const reopened = (await (await request.get(`${scope}/mapping`)).json()).decisions[0];
  expect(reopened.status).toBe('draft'); expect(reopened.revision_number).toBe(3); expect(reopened.reviewed_at).toBeNull();
  await page.getByRole('link', { name: 'Mapping History', exact: true }).click();
  await page.getByLabel('Filename filter').fill(filename);
  await page.getByRole('button', { name: `View history ${a.mapping_decision_id}`, exact: true }).click();
  await expect(details.getByText('Mapping Reopened', { exact: true })).toBeVisible();
  for (const format of ['csv', 'json'] as const) {
    const pending = page.waitForEvent('download');
    await page.getByRole('button', { name: `Export history ${format.toUpperCase()}`, exact: true }).click();
    const content = await readFile((await (await pending).path())!, 'utf8');
    expect(content).not.toContain('Synthetic Person 0'); expect(content).not.toContain('sample_values');
    expect(content).toContain('mapping_reopened');
    if (format === 'json') expect(JSON.parse(content).every((event: { entity_id: string }) => decisions.some((item: { mapping_decision_id: string }) => item.mapping_decision_id === event.entity_id))).toBe(true);
  }
  await page.goto(`/#workspace?file=${file.source_file_id}`);
  await page.goto(`/#workspace?view=headers&file=${file.source_file_id}&sheet=${sheet.source_sheet_id}`);
  const headerRow = page.getByLabel('Header row (starts at 1)', { exact: true });
  await headerRow.fill('5');
  page.once('dialog', dialog => dialog.accept());
  const reextracted = page.waitForResponse(response => new URL(response.url()).pathname.endsWith(`${scope}/extract`) && response.request().method() === 'POST' && response.status() === 200);
  await page.getByRole('button', { name: 'Re-extract headers', exact: true }).click();
  await reextracted;
  await expect(page.getByText('Synthetic Person 0', { exact: true }).first()).toBeVisible();
  const fresh = (await (await request.get(`${scope}/mapping`)).json());
  expect(fresh.decisions).toEqual([]); expect(fresh.headers[0].extraction_revision).toBe(2);
  await page.getByRole('link', { name: 'Mapping History', exact: true }).click();
  await page.getByLabel('Filename filter').fill(filename);
  await page.getByRole('button', { name: `View history ${a.mapping_decision_id}`, exact: true }).click();
  await expect(details.getByText('Mapping Reopened', { exact: true })).toBeVisible();
  await expect(page.getByText('Superseded source header', { exact: true }).first()).toBeVisible();
  await page.getByRole('region', { name: 'Mapping history records' }).locator('.table-responsive').evaluate(element => { element.scrollLeft = 0; });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-5/mapping-history.png'), fullPage: false });
  const extraction = (await (await request.get(`/api/audit-events?entity_id=${sheet.source_sheet_id}`)).json()).items;
  expect(extraction.at(-1).event_type).toBe('source_sheet_reextracted');
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-5/mobile-history.png'), fullPage: false });
});

test('two browser editors reject stale writes and preserve local edits until reload', async ({ page, context, request }) => {
  test.setTimeout(90000);
  const upload = await request.post('/api/files', { multipart: { file: { name: `phase5_conflict_${randomUUID()}.csv`, mimeType: 'text/csv', buffer: Buffer.from('Name\nSynthetic\n') } } });
  const file = await upload.json(); const sheet = file.sheets[0]; const scope = `/api/files/${file.source_file_id}/sheets/${sheet.source_sheet_id}`;
  const headers = (await (await request.post(`${scope}/extract`, { data: { header_row: 0 } })).json()).headers;
  expect((await request.put(`${scope}/mapping`, { data: { decisions: [{ source_header_id: headers[0].source_header_id, standardized_col_id: 'synthetic.member_id', lob_target_id: 'synthetic.demographics', status: 'draft', revision_number: 0 }] } })).status()).toBe(200);
  const other = await context.newPage();
  for (const editor of [page, other]) {
    await editor.goto(`/#workspace?file=${file.source_file_id}`);
    await editor.getByRole('link', { name: 'Manual Mapping', exact: true }).click();
    await expect(editor.getByLabel('Standard column A', { exact: true })).toHaveValue('synthetic.member_id');
  }
  await page.getByLabel('Standard column A', { exact: true }).selectOption('synthetic.member_first_name');
  const winner = page.waitForResponse(response => new URL(response.url()).pathname.endsWith(`${scope}/mapping`) && response.request().method() === 'PUT');
  await page.getByRole('button', { name: 'Save mappings', exact: true }).click(); expect((await winner).status()).toBe(200);
  await other.getByLabel('Standard column A', { exact: true }).selectOption('synthetic.member_last_name');
  const stale = other.waitForResponse(response => new URL(response.url()).pathname.endsWith(`${scope}/mapping`) && response.request().method() === 'PUT');
  await other.getByRole('button', { name: 'Save mappings', exact: true }).click(); expect((await stale).status()).toBe(409);
  await expect(other.getByRole('button', { name: 'Reload saved mappings', exact: true })).toBeVisible();
  await expect(other.getByLabel('Standard column A', { exact: true })).toHaveValue('synthetic.member_last_name');
  await other.getByRole('region', { name: 'Manual mapping workspace', exact: true }).screenshot({ path: path.resolve('../.local/cr001-tests/legacy/phase-5/revision-conflict.png') });
  other.once('dialog', dialog => dialog.dismiss());
  await other.getByRole('button', { name: 'Reload saved mappings', exact: true }).click();
  await expect(other.getByLabel('Standard column A', { exact: true })).toHaveValue('synthetic.member_last_name');
  other.once('dialog', dialog => dialog.accept());
  await other.getByRole('button', { name: 'Reload saved mappings', exact: true }).click();
  await expect(other.getByLabel('Standard column A', { exact: true })).toHaveValue('synthetic.member_first_name');
  const persisted = (await (await request.get(`${scope}/mapping`)).json()).decisions[0];
  expect(persisted.revision_number).toBe(2);
  expect((await (await request.get(`/api/mapping-history/${persisted.mapping_decision_id}/events`)).json()).total).toBe(2);
  await other.close();
});
