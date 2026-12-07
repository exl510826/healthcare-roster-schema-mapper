import type { Page } from '@playwright/test';

export async function useManualUpload(page: Page, keepWorkbook = false) {
  await page.route('**/api/files', async route => {
    const request = route.request();
    const body = request.postDataBuffer();
    if (request.method() !== 'POST' || !body) return route.fallback();
    // Latin-1 round trips each byte while only changing ASCII multipart fields.
    const form = body.toString('latin1')
      .replace('name="run_sheet_pipeline"\r\n\r\ntrue', 'name="run_sheet_pipeline"\r\n\r\nfalse');
    const upload = keepWorkbook
      ? form.replace('name="splitter_mode"\r\n\r\nauto', 'name="splitter_mode"\r\n\r\nkeep')
      : form;
    await route.fallback({ postData: Buffer.from(upload, 'latin1') });
  });
}
