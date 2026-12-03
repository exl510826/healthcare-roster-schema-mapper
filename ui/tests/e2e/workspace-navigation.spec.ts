import { expect, test } from '@playwright/test';

test('files move through work queues and then appear in history', async ({ page }) => {
  const schema = 'MEDICAID_PROVIDER_DEMOGRAPHICS_V2';
  const sheetPath = '/api/files/file-test/sheets/sheet-test';
  const header = { source_header_id: 'header-test', source_sheet_id: 'sheet-test', column_index: 0, column_letter: 'A', raw_header: 'NPI', normalized_header: 'npi', inferred_data_type: 'string', sample_values: ['0123456789'], neighbor_headers: { left: null, right: null } };
  let uploaded = false;
  let extracted = false;
  let confirmed = false;
  let started = false;
  let approved = false;
  const file = () => ({ source_file_id: 'file-test', original_filename: 'synthetic.csv', file_type: 'csv', file_size_bytes: 20, status: 'parsed', output_schema_id: schema, sheets: [{ source_sheet_id: 'sheet-test', sheet_name: 'Roster', sheet_index: 0, is_selected: extracted, selected_header_row: extracted ? 0 : null, current_extraction_revision: extracted ? 1 : 0 }] });
  const metrics = { total: 1, processed: 1, resolved: 1, unresolved: 0, failed: 0, final_sources: { manual: 1 }, attempts: {} };
  const run = () => ({ file_id: 'file-test', filename: 'synthetic.csv', sheet_name: 'Roster', run_id: 'run-test', source_sheet_id: 'sheet-test', extraction_revision: 1, mapping_revision: 1, edit_version: 1, status: approved ? 'approved' : 'draft', rows: [{ source_header_id: 'header-test', standardized_col_id: 'npi', lob_target_id: 'target', status: 'draft', decision_kind: 'mapping', tier_used: 'manual', reasoning_summary: 'Synthetic match', processing_status: 'done', candidates: [], provenance_json: {} }], config: { file_id: 'file-test', output_schema_id: schema, model: 'qwen3:8b', local_only: true }, approved_snapshot: approved ? { headers: [header], governance: [] } : null, metrics });
  const card = () => ({ source_file_id: 'file-test', source_sheet_id: 'sheet-test', parent_filename: 'synthetic.csv', display_filename: 'synthetic.csv', sheet_name: 'Roster', sheet_type_required: false, output_schema_id: schema, header_status: confirmed ? 'headers_saved' : extracted ? 'extracted_unconfirmed' : 'pending', mapping_enabled: confirmed, revision: extracted ? 1 : 0, header_row: extracted ? 0 : null, header_count: extracted ? 1 : 0, state_version: confirmed ? 1 : 0, mapping: started ? { run_id: 'run-test', status: run().status, mapping_revision: 1, metrics } : null });
  const mapping = { headers: [header], decisions: [], canonical_columns: [{ canonical_id: 'npi', canonical_name: 'PROVIDER_NPI', description: 'National Provider Identifier', default_lob_target_id: 'target', allowed_lob_target_ids: ['target'] }], lob_targets: [{ lob_target_id: 'target', lob_target_name: 'NPI' }] };

  // All test data and writes are confined to this browser's route fixtures.
  await page.route('**/api/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    let data: unknown;
    if (path === '/api/health') data = { status: 'ok', database: 'connected' };
    else if (path === '/api/output-schemas') data = [{ output_schema_id: schema, schema_name: 'Provider Demographics', version: 2, source_lob: 'MEDICAID', active: true }];
    else if (path === '/api/sheet-cards') data = { cards: uploaded ? [card()] : [], has_more: false };
    else if (path === '/api/files' && request.method() === 'POST') { uploaded = true; data = file(); }
    else if (path === '/api/files/file-test') data = file();
    else if (path === sheetPath + '/preview') data = { suggested_header_row: 0, detection_status: 'ambiguous', candidate_scores: [], rows: [{ row_index: 0, values: ['NPI'] }, { row_index: 1, values: ['0123456789'] }], available_rows: 2, max_header_row: 1, column_count: 1, preview_max_columns: 1, rows_truncated: false };
    else if (path === sheetPath + '/headers') data = extracted ? [header] : [];
    else if (path === sheetPath + '/workflow') data = card();
    else if (path === sheetPath + '/extract') { extracted = true; data = { header_row: 0, headers: [header], sampling_truncated: false }; }
    else if (path === sheetPath + '/workflow/confirm') { confirmed = true; data = card(); }
    else if (path === sheetPath + '/mapping') data = mapping;
    else if (path === sheetPath + '/workflow/runs') { started = true; data = run(); }
    else if (path === '/api/sheet-runs/auto-approvals') data = [];
    else if (path === '/api/sheet-runs/run-test/validation') data = [{ source_header_id: header.source_header_id, guardrails: [] }];
    else if (path === '/api/sheet-runs/run-test') data = run();
    else if (path === '/api/sheet-runs/run-test/approve') { approved = true; data = run(); }
    else if (path === '/api/sheet-runs' && url.searchParams.get('historical') === 'true') data = approved ? [run()] : [];
    else return route.abort();
    await route.fulfill({ status: path === '/api/files' ? 201 : 200, json: data });
  });

  const nav = page.getByRole('navigation', { name: 'Main navigation' });
  const go = (name: string) => nav.getByRole('link', { name, exact: true }).click();
  await page.goto('/');
  for (const name of ['Workspace', 'Observability', 'History', 'Admin']) await expect(nav.getByRole('group', { name, exact: true })).toBeVisible();
  await expect(nav.getByRole('group', { name: 'Observability' }).getByRole('link', { name: 'File Lifecycle' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Process a File', exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Choose Output Format' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Select a File to Map' })).toBeVisible();
  await expect(page.getByRole('combobox')).toHaveCount(1);
  await page.getByLabel('Roster file').setInputFiles({ name: 'synthetic.csv', mimeType: 'text/csv', buffer: Buffer.from('NPI\n0123456789\n') });
  await expect(page.getByRole('link', { name: 'Review uploaded headers' })).toBeVisible();
  await page.getByRole('link', { name: 'View File Lifecycle', exact: true }).click();
  const lifecycle = page.getByRole('article', { name: 'Processing sheet Roster' });
  await expect(lifecycle).toContainText('Headers Pending');
  await expect(page.getByLabel('Roster file')).toHaveCount(0);
  await expect(page.getByRole('combobox')).toHaveCount(0);
  await page.reload();
  await expect(nav.getByRole('link', { name: 'Process a File' })).toHaveAttribute('aria-current', 'page');
  await expect(page).toHaveURL(/#workspace$/);
  await go('Review Headers');
  await expect(page.getByRole('article', { name: 'Sheet Roster' })).toBeVisible();
  const headerFilters = page.getByRole('group', { name: 'Review Headers filters' });
  await headerFilters.getByRole('button', { name: 'Waiting for confirmation' }).press('Enter');
  await expect(page.getByRole('combobox', { name: 'Header status' })).toHaveCount(0);
  await expect(page.getByRole('article', { name: 'Sheet Roster' })).toHaveCount(0);
  await headerFilters.getByRole('button', { name: 'Ready to review' }).click();
  await expect(headerFilters.getByRole('button', { name: 'Ready to review' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByLabel('Roster file')).toHaveCount(0);
  await go('Header History');
  await expect(page.getByText('No saved headers or rejected sheets on this page.')).toBeVisible();
  await go('Map Columns');
  await expect(page.getByText('No sheets on this page are waiting for mapping.')).toBeVisible();

  await page.goto('/#header-history?view=headers&file=file-test&sheet=sheet-test');
  await expect(nav.getByRole('link', { name: 'Review Headers' })).toHaveAttribute('aria-current', 'page');
  await expect(page.getByRole('combobox', { name: 'Worksheet', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Select row 1', exact: true })).toHaveAttribute('aria-pressed', 'true');
  const headerActions = page.getByRole('region', { name: 'Header review actions' });
  const saveHeader = headerActions.getByRole('button', { name: 'Save Header', exact: true });
  await expect(saveHeader).toBeDisabled();
  await expect(headerActions.getByRole('button', { name: 'Reject Sheet', exact: true })).toBeEnabled();
  await page.getByRole('button', { name: 'Select row 2', exact: true }).click();
  await expect(page.getByLabel('Header row (starts at 1)')).toHaveValue('2');
  await page.getByRole('button', { name: 'Use suggested row' }).click();
  await expect(page.getByLabel('Header row (starts at 1)')).toHaveValue('1');
  await page.getByRole('button', { name: 'Extract Headers', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Go to Mapping' })).toHaveCount(0);
  await saveHeader.click();
  const mappingLink = headerActions.locator('.alert-success').getByRole('link', { name: 'Go to Mapping' });
  await expect(mappingLink).toBeVisible();
  await mappingLink.click();
  await expect(page.getByRole('row', { name: 'Mapping column A' })).toBeVisible();
  const columnFilters = page.getByRole('group', { name: 'Column review filters' });
  await columnFilters.getByRole('button', { name: 'No output mapping' }).click();
  await expect(page.getByRole('combobox', { name: 'Review filter' })).toHaveValue('no_mapping');
  await expect(page.getByRole('row', { name: 'Mapping column A' })).toHaveCount(0);
  await columnFilters.getByRole('button', { name: 'All columns' }).click();
  await go('Past Mappings');
  await expect(page.getByText('No past mappings on this page.')).toBeVisible();
  await go('Map Columns');
  await page.getByRole('group', { name: 'Map Columns filters' }).getByRole('button', { name: 'Drafts to review' }).click();
  await expect(page.getByRole('combobox', { name: 'Mapping status' })).toHaveValue('draft');
  await page.getByRole('link', { name: 'Continue Mapping', exact: true }).click();
  await expect(page.getByRole('row', { name: 'Mapping column A' })).toBeVisible();

  await page.goto('/#history?view=mapping&file=file-test&sheet=sheet-test&revision=1&run=run-test');
  await expect(nav.getByRole('link', { name: 'Map Columns', exact: true })).toHaveAttribute('aria-current', 'page');
  const approve = page.getByRole('button', { name: 'Approve File Mapping' });
  await expect(approve).toBeEnabled();
  page.once('dialog', dialog => dialog.accept());
  await approve.click();
  await expect(page.getByText(/Entire sheet approved/)).toBeVisible();
  await go('File Lifecycle');
  await expect(lifecycle).toContainText('Mapping Approved');
  await go('Past Mappings');
  await expect(page.getByRole('link', { name: 'Mapping Excel', exact: true })).toBeVisible();
  await page.getByRole('group', { name: 'Past mapping filters' }).getByRole('button', { name: 'Failed', exact: true }).click();
  await expect(page.getByRole('combobox', { name: 'Mapping status' })).toHaveValue('failed');
  await expect(page.getByRole('link', { name: 'Mapping Excel', exact: true })).toHaveCount(0);
  await page.getByRole('combobox', { name: 'Mapping status' }).selectOption('approved');
  await expect(page.getByRole('group', { name: 'Past mapping filters' }).getByRole('button', { name: 'Approved' })).toHaveAttribute('aria-pressed', 'true');
  await go('Header History');
  await expect(page.getByRole('link', { name: 'Headers Excel', exact: true })).toBeVisible();

  for (const width of [390, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    for (const name of ['Process a File', 'File Lifecycle', 'Review Headers', 'Map Columns', 'Header History', 'Past Mappings']) {
      await go(name);
      await expect(page.getByRole('heading', { name, exact: true })).toBeVisible();
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
      if (name === 'Process a File') {
        await expect(page.getByLabel('Roster file')).toBeEnabled();
        const [pane, first, second] = await Promise.all([
          page.locator('#main-content').boundingBox(),
          page.getByRole('region', { name: 'Choose Output Format' }).boundingBox(),
          page.getByRole('region', { name: 'Select a File to Map' }).boundingBox(),
        ]);
        expect(Math.abs(first!.x + first!.width / 2 - (pane!.x + pane!.width / 2))).toBeLessThan(1);
        expect(second!.x).toBeCloseTo(first!.x);
        expect(second!.width).toBeCloseTo(first!.width);
        expect(second!.y - (first!.y + first!.height)).toBeGreaterThan(24);
      }
    }
  }
});
