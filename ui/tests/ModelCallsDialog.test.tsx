import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import ModelCallsDialog from '../src/ModelCallsDialog';
import type { ModelCalls } from '../src/ModelCallsDialog';
import { workflowRequest } from '../src/sheetWorkflowApi';
vi.mock('../src/sheetWorkflowApi', () => ({ workflowRequest: vi.fn(), downloadUrl: (p: string) => '/api/' + p }));
const data: ModelCalls = { run_id: 'run', provider: 'qwen', extraction_revision: 1, mapping_revision: 2,
  notice: 'Actual saved prompts and visible responses. Private thinking excluded.',
  columns: [{ source_header_id: 'h1', column_letter: 'A', raw_header: 'Vendor NPI', tier: 'slm', call_count: 1, note: 'Captured call(s) below.' }, { source_header_id: 'h2', column_letter: 'B', raw_header: 'First', tier: 'tier_1', call_count: 0, note: 'Resolved using approved memory; no model call needed.' }],
  calls: [{ request_id: 'abc', header_ids: ['h1'], attempt: 1, status: 'timeout', latency_ms: 180000, timeout_seconds: 180, started_at: '2026-10-18', inherited: true, mapping_revision: 1,
    request: { messages: [{ role: 'user', content: 'Masked sample [ID]' }], stream: false }, response: { capture_note: 'No complete answer received.' } }] };
beforeEach(() => {
  vi.resetAllMocks();
  HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) { this.open = true; });
  HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) { this.open = false; });
  vi.mocked(workflowRequest).mockResolvedValue(data);
});
it('shows actual request, timeout and inherited call with both downloads and per-column filter', async () => {
  const close = vi.fn(); render(<ModelCallsDialog runId="run" provider="qwen" close={close} />);
  expect(await screen.findByText(/Masked sample/)).toBeVisible();
  expect(screen.getByRole('dialog')).toHaveAccessibleName('QWEN prompts & responses');
  for (const format of ['txt', 'md']) expect(screen.getByRole('link', { name: `Download .${format}` })).toHaveAttribute('href', `/api/sheet-runs/run/model-calls/download?provider=qwen&format=${format}`);
  expect(screen.getByText(/Kept from earlier M1/)).toBeVisible(); expect(screen.getByText(/Other files can continue/)).toBeVisible();
  await userEvent.selectOptions(screen.getByLabelText('Show calls for column'), 'h2');
  expect(screen.getByText(/No captured calls for this column/)).toBeVisible(); expect(screen.queryByText('Request / prompt')).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Close' })); expect(close).toHaveBeenCalledOnce();
});
it('shows honest older-run empty state and restores focus after close', async () => {
  vi.mocked(workflowRequest).mockResolvedValue({ ...data, calls: [] });
  const opener = document.createElement('button'); document.body.appendChild(opener); opener.focus();
  const view = render(<ModelCallsDialog runId="run" provider="jev" close={() => {}} />);
  expect(await screen.findByText(/Older prompts cannot be recreated/)).toBeVisible(); expect(screen.getByRole('button', { name: 'Close' })).toHaveFocus();
  view.unmount(); expect(opener).toHaveFocus(); opener.remove();
});
it('shows failure without presenting a fake response', async () => {
  vi.mocked(workflowRequest).mockRejectedValue(new Error('Database unavailable.'));
  render(<ModelCallsDialog runId="run" provider="qwen" close={() => {}} />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Database unavailable.'); expect(screen.queryByRole('link', { name: 'Download .txt' })).not.toBeInTheDocument();
});
