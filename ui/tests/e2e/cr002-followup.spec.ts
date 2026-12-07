import { useManualUpload } from './manualUpload';
import { expect, test } from '@playwright/test';
import type { APIRequestContext, Page } from '@playwright/test';
import { randomUUID } from 'node:crypto';
const schema = 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1';
const evidence = async (request: APIRequestContext) => (await (await request.get('/api/cr002-followup/evidence')).json()).counts;
async function create(request: APIRequestContext) {
  const token = randomUUID().slice(0, 8);
  const name = `MEDICAID_TX_${token}_Followup_20261018T150000.csv`;
  const headers = [`${token} NPI`, `${token} First Name`, `${token} Vendor NPI`, ...Array.from({length: 4}, (_, i) => `${token} Vendor Note ${i}`)];
  const buffer = Buffer.from(headers.join(',') + '\n0123456789,Asha,0123456789,Synthetic,Synthetic,Synthetic,Synthetic\n');
  const file = {name, mimeType: 'text/csv', buffer};
  const response = await request.post('/api/files', {multipart: {output_schema_id: schema, file}});
  expect(response.status()).toBe(201);
  const uploaded = await response.json(); const sheet = uploaded.sheets[0].source_sheet_id;
  return {payload: file, uploaded, sheet, root: `/api/files/${uploaded.source_file_id}/sheets/${sheet}`};
}
async function confirm(request: APIRequestContext, root: string) {
  expect((await request.post(root + '/extract', {data: {header_row: 0, expected_revision: 0}})).status()).toBe(200);
  const card = await (await request.get(root + '/workflow')).json();
  expect((await request.post(root + '/workflow/confirm', {data: {expected_revision: 1, state_version: card.state_version, header_row: 0}})).status()).toBe(200);
}
async function finished(page: Page) {
  await expect(page.locator('.mapping-table')).toBeVisible();
  await expect(page.getByText(/Mapping run (queued|running):/)).toBeHidden();
}
async function contained(page: Page, label: string) {
  const report = await page.evaluate(() => {
    const outside: string[] = [];
    for (const el of document.querySelectorAll<HTMLElement>('main .btn, main .note-card, main .roster-card')) {
      if (!el.checkVisibility() || el.closest('.table-responsive') || el.closest('details:not([open])')) continue;
      const parent = el.parentElement?.closest('.note-card, .roster-card, .catalogue-panel') || document.querySelector('main')!;
      const r = el.getBoundingClientRect(), p = parent.getBoundingClientRect();
      if (r.left < p.left - 2 || r.right > p.right + 2 || (!el.closest('.extracted-header-viewport') && (r.top < p.top - 2 || r.bottom > p.bottom + 2))) outside.push(el.textContent?.slice(0, 100) || el.tagName);
    }
    return {width: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth, outside};
  });
  expect(report.scroll, label + ' document width').toBeLessThanOrEqual(report.width + 1);
  expect(report.outside, label + ' card/button containment').toEqual([]);
}
test.beforeAll(async ({ request }) => {
  expect((await request.get('/api/health')).headers()['x-mapper-test-database']).toBe('agent_parser_cr001_test');
  expect((await request.post('/api/semantic/rebuild')).ok()).toBeTruthy();
});
test('exact Tier 0 replay notifies on any page and exposes the saved exports', async ({ page, request }) => {
  const token = randomUUID().slice(0, 8);
  const headers = `First Name ${token},Last Name ${token},Routing Note ${token}`;
  async function roster(label: string, values: string) {
    const name = `MEDICAID_TX_${token}_${label}_20261018T150000.csv`;
    const response = await request.post('/api/files', {multipart: {output_schema_id: schema,
      file: {name, mimeType: 'text/csv', buffer: Buffer.from(`${headers}\n${values}\n`)}}});
    expect(response.status()).toBe(201);
    const file = await response.json();
    const root = `/api/files/${file.source_file_id}/sheets/${file.sheets[0].source_sheet_id}`;
    await confirm(request, root);
    return {name, root};
  }
  const original = await roster('TierZeroSeed', 'Asha,Rao,Operations');
  const started = await request.post(original.root + '/workflow/runs', {data: {expected_revision: 1}});
  expect(started.ok()).toBeTruthy();
  const path = '/api/sheet-runs/' + (await started.json()).run_id;
  await expect.poll(async () => (await (await request.get(path)).json()).status).toBe('draft');
  const run = await (await request.get(path)).json();
  const draft = await request.put(path, {data: {edit_version: run.edit_version, edits: run.rows.map(
    (row: {source_header_id: string}, index: number) => ({
      source_header_id: row.source_header_id,
      standardized_col_id: ['medicaid.v1.provider_first_name', 'medicaid.v1.provider_last_name'][index] ?? null,
      no_mapping: index === 2,
    }),
  )}});
  expect(draft.ok()).toBeTruthy();
  expect((await request.post(path + '/approve', {data: {
    edit_version: (await draft.json()).edit_version, reviewer: 'Browser test reviewer', attested: true,
  }})).ok()).toBeTruthy();

  const replay = await roster('TierZeroReplay', '18,Lee,Delivery');
  const before = await evidence(request);
  const feedPath = '/api/sheet-runs/auto-approvals';
  const approvalPosts: string[] = [];
  page.on('request', req => { if (req.method() === 'POST' && req.url().endsWith('/approve')) approvalPosts.push(req.url()); });
  await page.goto('/#file-lifecycle');
  const card = page.getByRole('article').filter({has: page.getByRole('heading', {name: replay.name, exact: true})});
  await card.getByRole('link', {name: 'Start Mapping', exact: true}).click();
  await expect(page.getByRole('status').filter({hasText: 'Auto-approved (Tier 0).'})).toContainText('All 3 columns reused exact, previously approved decisions.');
  const notifications = page.getByRole('region', {name: 'Mapping notifications'});
  await expect(notifications.getByText(replay.name, {exact: true})).toBeVisible();
  await expect(notifications.getByText(/every column reused a previously approved Tier 0 decision/i)).toBeVisible();
  await notifications.getByRole('button', {name: 'Dismiss approval notification'}).click();
  await expect(notifications.getByText(replay.name, {exact: true})).toHaveCount(0);
  await expect(page.getByRole('button', {name: 'Approve File Mapping'})).toHaveCount(0);
  await expect(page.getByRole('button', {name: 'Edit Mapping', exact: true})).toBeEnabled();
  await page.getByRole('button', {name: 'Details A', exact: true}).click();
  await expect(page.getByRole('region', {name: 'Policy details'})).toContainText('Manual review checks were not required.');
  expect(await evidence(request)).toEqual(before);
  expect(approvalPosts).toEqual([]);
  const exportHref = await page.getByRole('link', {name: 'Mapping JSON', exact: true}).getAttribute('href');
  const exported = await request.get(exportHref!);
  expect(exported.ok()).toBeTruthy();
  const snapshot = await exported.json();
  expect(snapshot.approval_mode).toBe('automatic_tier_0');
  expect(snapshot.governance).toEqual([]);
  expect(snapshot.metrics.no_mapping).toBe(1);
  await page.getByRole('link', {name: 'Past Mappings', exact: true}).click();
  const history = page.getByRole('article').filter({has: page.getByRole('heading', {name: replay.name, exact: true})});
  await expect(history).toContainText('Auto-approved (Tier 0)');
  await page.getByRole('link', {name: 'File Lifecycle', exact: true}).click();
  await expect(card).toContainText('Auto-approved (Tier 0)');
  const background = await roster('TierZeroBackground', '19,Chen,Dispatch');
  expect((await request.post(background.root + '/workflow/runs', {data: {expected_revision: 1}})).ok()).toBeTruthy();
  await expect(page.getByRole('heading', {name: 'File Lifecycle', exact: true})).toBeVisible();
  await expect(notifications.getByText(background.name, {exact: true})).toBeVisible();
  await notifications.getByRole('link', {name: 'View approved mapping', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Map Columns', exact: true})).toBeVisible();
  await expect(page.getByRole('status').filter({hasText: 'Auto-approved (Tier 0).'})).toBeVisible();
  const polledAfterReload = page.waitForResponse(response => response.url().endsWith(feedPath) && response.ok());
  await page.reload();
  await polledAfterReload;
  await page.waitForResponse(response => response.url().endsWith(feedPath) && response.ok());
  await expect(notifications.getByRole('link', {name: 'View approved mapping', exact: true})).toHaveCount(0);
  // A fresh tab must not announce approvals that were already in history when it opened.
  const newTab = await page.context().newPage();
  const initialFeed = newTab.waitForResponse(response => response.url().endsWith(feedPath) && response.ok());
  await newTab.goto('/#workspace');
  await initialFeed;
  await newTab.waitForResponse(response => response.url().endsWith(feedPath) && response.ok());
  await expect(newTab.getByRole('region', {name: 'Mapping notifications'}).getByRole('link')).toHaveCount(0);
  await newTab.close();
});
test('separate phases, batched providers, both stars, dropdowns, reuse, and observability', async ({ page, request }) => {
  const data = await create(request); const before = await evidence(request);
  await page.goto('/#workspace');
  await expect(page.getByRole('heading', {name: 'Process a File', exact: true})).toBeVisible();
  await expect(page.getByLabel('Roster file')).toBeEnabled();
  const nav = page.getByRole('navigation', {name: 'Main navigation'});
  await expect(nav.getByRole('link')).toHaveText(['▦Process a File', '≡Review Headers', '⇄Map Columns', '◷File Lifecycle', 'Header History', 'Past Mappings', '≡Standard Columns', '✓Tier 3 Review', 'ⓘSystem Information']);
  await nav.getByRole('link', {name: 'File Lifecycle', exact: true}).click();
  const observed = page.getByRole('article').filter({has: page.getByRole('heading', {name: data.payload.name, exact: true})});
  await expect(observed).toContainText('Mapping Locked');
  await confirm(request, data.root);
  await page.getByRole('button', {name: 'Refresh status'}).click();
  await expect(observed).toContainText('Ready for Mapping');
  await observed.getByRole('link', {name: 'Start Mapping', exact: true}).click(); await finished(page);
  await expect(page.getByText('★ JEV ·', {exact: true}).first()).toBeVisible();
  await expect(page.getByText('★ QWEN ·', {exact: true}).first()).toBeVisible();
  await expect(page.getByLabel('Search Standard column A', {exact: true})).toBeEnabled();
  const after = await evidence(request);
  const jevSizes = after.jev_batches.slice(before.jev_batches.length).map((b: string[]) => b.length);
  expect(jevSizes.reduce((a: number, b: number) => a + b, 0)).toBe(7);
  expect(jevSizes.every((n: number) => n >= 1 && n <= 4)).toBeTruthy();
  expect(jevSizes.some((n: number) => n > 1)).toBeTruthy();
  expect(after.qwen_batches.slice(before.qwen_batches.length).map((b: string[]) => b.length)).toEqual([3, 2]);
  const run = new URLSearchParams(page.url().split('?')[1]).get('run');
  await page.screenshot({path: '../.local/cr002-followup/batch-review.png', fullPage: true});
  const savedRunUrl = page.url();
  await page.reload();
  await expect(page.getByRole('heading', {name: 'Process a File', exact: true})).toBeVisible();
  await page.goto(savedRunUrl); await finished(page); expect(await evidence(request)).toEqual(after);
  await expect(page.getByRole('region', {name: 'Mapping metrics'})).toContainText(`JEV attempted: ${jevSizes.length}`);
  for (const width of [1440, 1024, 390]) { await page.setViewportSize({width, height: 1000}); await contained(page, `expanded metrics ${width}`); }
  await page.screenshot({path: '../.local/cr002-followup/metrics-mobile.png', fullPage: true});
  await page.getByRole('link', {name: 'Header History', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Header History', exact: true})).toBeVisible();
  await expect(page.getByRole('button', {name: 'Metrics', exact: true})).toHaveCount(0);
  await expect(page.getByRole('link', {name: 'Manual Mapping', exact: true})).toHaveCount(0);
  await expect(page.getByLabel('Roster file', {exact: true})).toHaveCount(0);
  await page.getByRole('link', {name: 'Process a File', exact: true}).click();
  await page.getByRole('combobox', {name: 'Output format', exact: true}).selectOption(schema);
  await useManualUpload(page);
  await page.getByLabel('Roster file', {exact: true}).setInputFiles(data.payload);
  await expect(page.getByRole('region', { name: 'Complexity Processing' }).getByText(/1 ready for header review/)).toBeVisible();
  await page.getByRole('link', {name: 'Header History', exact: true}).click();
  const reused = page.getByRole('article').filter({hasText: 'Confirmed headers reused from an identical file'}).filter({has: page.getByRole('heading', {name: data.payload.name, exact: true})});
  await expect(reused).toBeVisible();
  await reused.getByRole('link', {name: 'View Saved Headers'}).click();
  await expect(page.getByText(/Reused from the database’s confirmed header row/)).toBeVisible();
  await expect(page.getByRole('button', {name: 'Manual Mapping', exact: true})).toHaveCount(0);
  await expect(page.getByRole('link', {name: 'Manual Mapping', exact: true})).toHaveCount(0);
  expect((await (await request.get(`/api/sheet-runs/${run}`)).json()).status).toBe('draft');
});
test('all navigation pages and both editors fit desktop, tablet and phone widths', async ({ page, request }) => {
  const data = await create(request); await confirm(request, data.root);
  const routes = [
    ['workspace', 'Process a File'], ['file-lifecycle', 'File Lifecycle'], ['headers', 'Review Headers'], ['mapping', 'Map Columns'],
    ['header-history', 'Header History'], ['history', 'Past Mappings'], ['canonical', 'Standard Columns'], ['settings', 'Tier 3 Review'], ['system', 'System Information'],
    [`header-history?view=headers&file=${data.uploaded.source_file_id}&sheet=${data.sheet}`, 'Review Headers'],
    [`history?view=mapping&file=${data.uploaded.source_file_id}&sheet=${data.sheet}&revision=1`, 'Map Columns'],
  ];
  for (const [route, title] of routes) {
    await page.goto('/#' + route); await expect(page.getByRole('heading', {name: title, exact: true})).toBeVisible();
    if (route.includes('view=mapping')) await finished(page);
    if (title === 'Standard Columns') await expect(page.getByText('PROVIDER_NPI', {exact: true}).first()).toBeVisible();
    if (title === 'Past Mappings') await page.getByText('Legacy mapping history and audit', {exact: true}).click();
    if (route.includes('view=headers')) await expect(page.getByRole('region', {name: 'Row preview'})).toBeVisible();
    for (const width of [1440, 1024, 390]) {
      await page.setViewportSize({width, height: 1000});
      await contained(page, `${title} ${width}`);
    }
    await page.screenshot({path: `../.local/cr002-followup/layout-${title.replaceAll(' ', '-')}.png`, fullPage: true});
  }
});


test('keyword search, routing evidence, selective retry and aligned actions work in a real browser', async ({ page, request }) => {
  const data = await create(request); await confirm(request, data.root);
  await page.goto(`/#history?view=mapping&file=${data.uploaded.source_file_id}&sheet=${data.sheet}&revision=1`);
  await finished(page);
  const id = new URLSearchParams(page.url().split('?')[1]).get('run');
  const original = await (await request.get(`/api/sheet-runs/${id}`)).json();
  const positive = page.getByRole('row', {name: 'Mapping column A', exact: true});
  await positive.getByLabel('Search Standard column A', {exact: true}).fill('identifier');
  await expect(positive.getByRole('combobox', {name: 'Standard column A', exact: true}).getByRole('option', {name: 'PROVIDER_NPI', exact: true})).toHaveCount(1);
  const fallback = page.getByRole('row', {name: 'Mapping column D', exact: true});
  await fallback.getByText('Why Qwen was used', {exact: true}).click();
  await expect(fallback).toContainText('JEV chose NEEDS_REVIEW');
  await expect(fallback).toContainText('JEV supplies no written explanation');
  page.on('dialog', dialog => dialog.accept());
  const before = await evidence(request);
  await fallback.getByRole('button', {name: 'Retry AI D', exact: true}).click();
  await expect(page).not.toHaveURL(new RegExp(`run=${id}`)); await finished(page);
  const newId = new URLSearchParams(page.url().split('?')[1]).get('run');
  const current = await (await request.get(`/api/sheet-runs/${newId}`)).json();
  expect(current.mapping_revision).toBe(original.mapping_revision + 1);
  expect(current.rows[0]).toEqual(original.rows[0]);
  const after = await evidence(request);
  expect(after.jev_batches.slice(before.jev_batches.length)).toEqual([[original.rows[3].source_header_id]]);
  expect(after.qwen_batches.slice(before.qwen_batches.length)).toEqual([[original.rows[3].source_header_id]]);
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(page).toHaveURL(new RegExp(`run=${newId}`));
  await expect(page.getByText(`H1 / M${current.mapping_revision}`, {exact: false})).toBeVisible();
  for (const width of [1440, 1024, 390]) {
    await page.setViewportSize({width, height: 1000}); await contained(page, `mapping action bar ${width}`);
    const actions = page.getByLabel('Mapping actions');
    for (const label of ['Save Draft', 'Approve File Mapping', 'Re-run Mapping']) await expect(actions.getByRole('button', {name: label, exact: true})).toBeVisible();
  }
  await page.screenshot({path: '../.local/mapping-refinements/mapping-actions-mobile.png', fullPage: true});
});

test('actual JEV and Qwen captures open after mapping, download and fit mobile', async ({ page, request }) => {
  const data = await create(request); await confirm(request, data.root);
  await page.goto(`/#history?view=mapping&file=${data.uploaded.source_file_id}&sheet=${data.sheet}&revision=1`); await finished(page);
  const run = new URLSearchParams(page.url().split('?')[1]).get('run');
  const before = await evidence(request);
  const actions = page.getByLabel('Mapping actions');
  for (const provider of ['JEV', 'QWEN']) {
    const opener = actions.getByRole('button', {name: `${provider} prompts & responses`, exact:true});
    await opener.click();
    const popup = page.getByRole('dialog', {name: `${provider} prompts & responses`, exact:true});
    await expect(popup).toBeVisible();
    await expect(popup.getByRole('heading', {name:'Request / prompt', exact:true}).first()).toBeVisible();
    await expect(popup).toContainText('Synthetic');
    await expect(popup).toContainText('01******89');
    const captures = await (await request.get(`/api/sheet-runs/${run}/model-calls?provider=${provider.toLowerCase()}`)).json();
    expect(captures.calls.length).toBeGreaterThan(0);
    for (const format of ['txt','md']) {
      const pendingDownload = page.waitForEvent('download');
      await popup.getByRole('link', {name:`Download .${format}`, exact:true}).click();
      const download = await pendingDownload;
      expect(download.suggestedFilename()).toBe(`${provider.toLowerCase()}-${run}.${format}`);
      const stream = await download.createReadStream(); const chunks: Buffer[]=[];
      for await (const chunk of stream!) chunks.push(Buffer.from(chunk));
      const text = Buffer.concat(chunks).toString('utf8');
      expect(text).toContain('Request / prompt'); expect(text).toContain('Visible response');
      expect(text).toContain('Synthetic'); expect(text).not.toContain('Authorization');
    }
    await popup.getByText('All columns: why a model was called or skipped', {exact:true}).click();
    await expect(popup).toContainText('captured calls');
    for (const width of [1440,390]) {
      await page.setViewportSize({width,height:900});
      const box = await popup.boundingBox(); expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x+box!.width).toBeLessThanOrEqual(width+1); expect(box!.height).toBeLessThanOrEqual(811);
      expect(await popup.evaluate(el => el.scrollWidth <= el.clientWidth+1)).toBeTruthy();
      await page.screenshot({path:`../.local/qwen-captures/${provider}-${width}.png`});
    }
    await page.keyboard.press('Escape'); await expect(popup).toBeHidden(); await expect(opener).toBeFocused();
  }
  expect(await evidence(request)).toEqual(before); // inspecting/downloads never call providers
});

test('a timed-out Qwen column remains reviewable and a later file finishes', async ({page,request}) => {
  const token=randomUUID().slice(0,8);
  const upload=await request.post('/api/files',{multipart:{output_schema_id:schema,file:{name:`deadline_${token}.csv`,mimeType:'text/csv',buffer:Buffer.from(`${token} Vendor deadlineprobe\nSynthetic\n`)}}});
  expect(upload.status()).toBe(201); const file=await upload.json(); const sheet=file.sheets[0].source_sheet_id;
  const root=`/api/files/${file.source_file_id}/sheets/${sheet}`; await confirm(request,root);
  await page.goto(`/#history?view=mapping&file=${file.source_file_id}&sheet=${sheet}&revision=1`); await finished(page);
  await expect(page.getByRole('row',{name:'Mapping column A',exact:true})).toContainText('total time limit');
  await expect(page.getByRole('button',{name:'Approve File Mapping',exact:true})).toBeDisabled();
  await page.getByRole('button',{name:'QWEN prompts & responses',exact:true}).click();
  const popup=page.getByRole('dialog'); await expect(popup.getByRole('heading',{name:/Call 1 · timeout/})).toBeVisible();
  await expect(popup).toContainText('No complete answer'); await popup.getByRole('button',{name:'Close',exact:true}).click();
  const next=await create(request); await confirm(request,next.root);
  await page.goto(`/#history?view=mapping&file=${next.uploaded.source_file_id}&sheet=${next.sheet}&revision=1`); await finished(page);
  await expect(page.getByText('★ JEV ·',{exact:true}).first()).toBeVisible();
});

test('approval explains duplicate columns, highlights them and clears after reviewed overrides', async ({page,request}) => {
  const data=await create(request); await confirm(request,data.root);
  await page.goto(`/#history?view=mapping&file=${data.uploaded.source_file_id}&sheet=${data.sheet}&revision=1`); await finished(page);
  for (const letter of ['A','B','C','D','E','F','G']) await page.getByRole('combobox',{name:`Standard column ${letter}`,exact:true}).selectOption(['A','B'].includes(letter)?'medicaid.v1.provider_npi':'NO_VALID_MAPPING');
  const readiness=page.getByRole('complementary',{name:'Approval readiness'});
  await expect(readiness).toContainText('Save Draft to check your latest changes');
  await page.getByRole('button',{name:'Save Draft',exact:true}).click();
  await expect(readiness).toContainText('PROVIDER_NPI is also selected for B:');
  const approve=page.getByRole('button',{name:'Approve File Mapping',exact:true});
  await expect(approve).toBeDisabled(); await expect(approve).toHaveAttribute('aria-describedby','approval-reasons');
  for (const letter of ['A','B']) await expect(page.getByRole('row',{name:`Mapping column ${letter}`,exact:true})).toHaveClass(/mapping-approval-blocked/);
  await expect(page.getByRole('row',{name:'Mapping column C',exact:true})).not.toHaveClass(/mapping-approval-blocked/);
  await page.getByLabel('Review filter',{exact:true}).selectOption('needs_review');
  await expect(page.locator('.mapping-table tbody tr')).toHaveCount(2);
  for (const width of [1440,390]) {
    await page.setViewportSize({width,height:1000}); await contained(page,`approval explanation ${width}`);
    await readiness.scrollIntoViewIfNeeded(); await page.screenshot({path:`../.local/approval-explanations/blocked-${width}.png`});
    const box=await readiness.boundingBox(); expect(box!.x).toBeGreaterThanOrEqual(0); expect(box!.x+box!.width).toBeLessThanOrEqual(width+1);
  }
  const before=await evidence(request);
  await page.getByLabel('Search columns',{exact:true}).fill('hidden-does-not-match');
  await expect(page.locator('.mapping-table tbody tr')).toHaveCount(0);
  for (const letter of ['A','B']) {
    await readiness.getByRole('button',{name:new RegExp(`^Review ${letter}:`)}).click();
    const details=page.getByRole('region',{name:'Mapping details',exact:true});
    await expect(details).toBeFocused(); await expect(details).toContainText(`Column ${letter}:`);
    await expect(page.getByLabel('Search columns',{exact:true})).toHaveValue('');
    await expect(page.getByLabel('Review filter',{exact:true})).toHaveValue('all');
    await details.getByLabel('Override rule',{exact:true}).selectOption('duplicate_canonical');
    await details.getByLabel('Override reason',{exact:true}).fill('Synthetic fixture: reviewed intentional duplicate source aliases.');
    await details.getByRole('button',{name:'Apply rule override',exact:true}).click();
    await expect(readiness).toContainText('Save Draft to check your latest changes');
    await page.getByRole('button',{name:'Save Draft',exact:true}).click();
    await expect(readiness).not.toContainText('Checking the saved mapping');
    if (letter === 'A') await expect(readiness.getByRole('button',{name:/^Review B:/})).toBeVisible();
  }
  await expect(approve).toBeEnabled(); await expect(readiness).toContainText('Ready for your approval');
  await expect(page.locator('.mapping-approval-blocked')).toHaveCount(0);
  expect(await evidence(request)).toEqual(before); // review/save/checks do not repeat inference
  // Actual governed whole-sheet approval still works after supported overrides.
  page.once('dialog',dialog=>dialog.accept()); await approve.click();
  await expect(page.getByText('Entire sheet approved. Its saved snapshot and exports are immutable.')).toBeVisible();
  await expect(readiness).toHaveCount(0);
});

test('approval shows validation failure, retry recovers and loading never enables approval', async ({page,request}) => {
  const data=await create(request); await confirm(request,data.root);
  await page.route('**/api/sheet-runs/*/validation',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'Synthetic validation service unavailable.'})}));
  await page.goto(`/#history?view=mapping&file=${data.uploaded.source_file_id}&sheet=${data.sheet}&revision=1`); await finished(page);
  const readiness=page.getByRole('complementary',{name:'Approval readiness'});
  const approve=page.getByRole('button',{name:'Approve File Mapping',exact:true});
  await expect(readiness).toContainText('Validation could not finish: Synthetic validation service unavailable.'); await expect(approve).toBeDisabled();
  for (const letter of ['A','B','C','D','E','F','G']) await page.getByRole('combobox',{name:`Standard column ${letter}`,exact:true}).selectOption('NO_VALID_MAPPING');
  await page.getByRole('button',{name:'Save Draft',exact:true}).click();
  await expect(readiness).toContainText('Validation could not finish: Synthetic validation service unavailable.');
  await page.unroute('**/api/sheet-runs/*/validation');
  let release = () => {};
  const gate = new Promise<void>(resolve => { release = resolve; });
  await page.route('**/api/sheet-runs/*/validation', async route => { await gate; await route.continue(); });
  await readiness.getByRole('button',{name:'Retry validation',exact:true}).click();
  await expect(readiness).toContainText('Checking the saved mapping'); await expect(approve).toBeDisabled();
  release();
  await expect(approve).toBeEnabled(); await expect(readiness).toContainText('Ready for your approval');
  const before=await evidence(request);
  await page.getByLabel('Reviewer',{exact:true}).fill(''); await expect(approve).toBeDisabled(); await expect(readiness).toContainText('Enter a reviewer name.');
  await page.getByLabel('Reviewer',{exact:true}).fill('synthetic_reviewer'); await expect(approve).toBeEnabled();
  expect(await evidence(request)).toEqual(before);
});
