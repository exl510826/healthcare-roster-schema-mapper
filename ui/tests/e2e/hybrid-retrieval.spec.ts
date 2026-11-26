import { expect, test } from '@playwright/test';
import { randomUUID } from 'node:crypto';

test('hybrid evidence survives mapping, reload and captured model requests', async ({page, request}) => {
  expect((await request.get('/api/health')).headers()['x-mapper-test-database']).toBe('agent_parser_cr001_test');
  expect((await request.post('/api/semantic/rebuild')).ok()).toBeTruthy();
  const token = randomUUID().slice(0, 8);
  const response = await request.post('/api/files', {multipart: {
    output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V2',
    file: {name: `MEDICAID_TX_${token}_Hybrid_20261025T110000.csv`, mimeType: 'text/csv',
      buffer: Buffer.from(`${token} National Provider Identifier,${token} Vendor First Name\n0123456789,Asha\n`)},
  }});
  expect(response.status()).toBe(201);
  const file = await response.json(), sheet = file.sheets[0].source_sheet_id;
  const root = `/api/files/${file.source_file_id}/sheets/${sheet}`;
  expect((await request.post(root + '/extract', {data: {header_row: 0, expected_revision: 0}})).ok()).toBeTruthy();
  const workflow = await (await request.get(root + '/workflow')).json();
  expect((await request.post(root + '/workflow/confirm', {data: {
    expected_revision: 1, state_version: workflow.state_version, header_row: 0,
  }})).ok()).toBeTruthy();
  await page.goto(`/#history?view=mapping&file=${file.source_file_id}&sheet=${sheet}&revision=1`);
  await expect(page.locator('.mapping-table')).toBeVisible();
  await expect(page.getByText(/Mapping run (queued|running):/)).toBeHidden();
  const row = page.getByRole('row', {name: 'Mapping column A', exact: true});
  await expect(row).toContainText('Hybrid rank 1');
  await expect(row).toContainText('BM25 #');
  await expect(row).toContainText('PROVIDER_NPI');
  const id = new URLSearchParams(page.url().split('?')[1]).get('run');
  const run = await (await request.get(`/api/sheet-runs/${id}`)).json();
  for (const record of run.rows) {
    expect(record.candidates).toHaveLength(5);
    for (const c of record.candidates) {
      expect(c.canonical_id).toMatch(/^medicaid\.v2\./);
      expect(c.retrieval_window).toBe(10);
      expect(c.rrf_constant).toBe(60);
      const expected = (c.cosine_contributed ? 1/(60+c.cosine_rank) : 0)
        + (c.bm25_contributed ? 1/(60+c.bm25_rank) : 0);
      expect(c.rrf_score).toBeCloseTo(expected, 12);
    }
    expect(record.provenance_json.retrieval_evidence).toHaveLength(5);
  }
  const before = await (await request.get('/api/cr002-followup/evidence')).json();
  const mappingUrl = page.url();
  await page.reload(); await page.goto(mappingUrl);
  await expect(row).toContainText('Hybrid rank 1');
  expect(await (await request.get('/api/cr002-followup/evidence')).json()).toEqual(before);
  for (const provider of ['JEV', 'QWEN']) {
    await page.getByRole('button', {name: `${provider} prompts & responses`, exact: true}).click();
    const popup = page.getByRole('dialog');
    await expect(popup).toContainText(provider === 'JEV'
      ? 'nationwide identifier' : 'Personal first or given name of the individual provider.');
    await page.keyboard.press('Escape');
  }
  for (const width of [1440, 390]) {
    await page.setViewportSize({width, height: 950});
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBeTruthy();
    await page.screenshot({path: `../.local/hybrid-production/browser-${width}.png`, fullPage: true});
  }
  await page.goto('/#settings');
  await expect(page.getByText('Window per search', {exact: true})).toBeVisible();
  await expect(page.getByText('BM25 + header-only cosine → RRF', {exact: true})).toBeVisible();
});
