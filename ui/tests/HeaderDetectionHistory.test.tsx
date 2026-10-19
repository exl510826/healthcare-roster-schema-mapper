import { render, screen, within, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import MappingWorkspace from '../src/HeaderDetectionHistory';
import * as api from '../src/ingestionApi';
import { listOutputSchemas } from '../src/outputSchemaApi';
import type { SheetCard } from '../src/sheetWorkflowApi';
import * as workflow from '../src/sheetWorkflowApi';
vi.mock('../src/sheetWorkflowApi', () => ({ listSheetCards: vi.fn(), headerAction: vi.fn(), downloadUrl: (p: string) => '/api/' + p, workflowPath: (f: string, s: string) => `files/${f}/sheets/${s}/workflow` }));
vi.mock('../src/ingestionApi', () => ({ listFiles: vi.fn(), uploadRoster: vi.fn() }));
vi.mock('../src/outputSchemaApi', () => ({ listOutputSchemas: vi.fn() }));
const pending: SheetCard = { source_file_id: 'file-1', source_sheet_id: 'sheet-1', parent_filename: 'same.csv', display_filename: 'same.csv', sheet_name: 'Pending roster', sheet_type: null, sheet_type_required: false, source_lob: 'MEDICAID', output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1', header_status: 'pending', mapping_enabled: false, revision: 0, header_row: null, header_count: 0, rejection_reason: null, state_version: 0, mapping: null };
const extracted: SheetCard = { ...pending, source_file_id: 'file-2', source_sheet_id: 'sheet-2', sheet_name: 'Saved roster', header_status: 'headers_saved', mapping_enabled: true, revision: 3, header_row: 2, header_count: 4 };
beforeEach(() => {
  vi.resetAllMocks(); window.localStorage.clear(); window.history.replaceState(null, '', '#workspace');
  vi.mocked(listOutputSchemas).mockResolvedValue([{ output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1', source_lob: 'MEDICAID', schema_name: 'Provider Demographics', version: 1, active: true }]);
  vi.mocked(workflow.listSheetCards).mockResolvedValue({ cards: [pending, extracted], has_more: false });
});
it('shows context above stable cards and distinct extraction states', async () => {
  render(<MappingWorkspace />);
  const one = await screen.findByRole('article', { name: 'Sheet Pending roster' });
  const two = screen.getByRole('article', { name: 'Sheet Saved roster' });
  expect(screen.getByLabelText('LOB Output').compareDocumentPosition(one) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(within(one).getByRole('status')).toHaveTextContent('Pending');
  expect(within(one).queryByText('Manual Mapping', { exact: true })).not.toBeInTheDocument();
  expect(within(two).getByRole('status')).toHaveTextContent('Headers Saved');
  expect(within(two).queryByText('Manual Mapping', { exact: true })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Metrics' })).not.toBeInTheDocument();
  expect(within(one).getByRole('link', { name: 'Header Detection' })).toHaveAttribute('href', '#header-history?view=headers&file=file-1&sheet=sheet-1');
  expect(screen.getAllByText('same.csv')).toHaveLength(2);
});
it('filters by output without mutating uploads', async () => {
  render(<MappingWorkspace />); await screen.findByText('Headers Saved', { exact: false });
  await userEvent.selectOptions(screen.getByLabelText('LOB Output'), '');
  await waitFor(() => expect(workflow.listSheetCards).toHaveBeenLastCalledWith('', 0, expect.any(AbortSignal)));
  expect(api.uploadRoster).not.toHaveBeenCalled();
});
it('rejects empty and unsupported attempts without creating an upload', async () => {
  render(<MappingWorkspace />); await screen.findByRole('article', { name: 'Sheet Pending roster' });
  await userEvent.setup({ applyAccept: false }).upload(screen.getByLabelText('Roster file'), new File(['bad'], 'bad.xls'));
  expect(screen.getByRole('alert')).toHaveTextContent('File Rejected');
  expect(screen.getByRole('alert')).toHaveTextContent('Unsupported file type');
  await userEvent.upload(screen.getByLabelText('Roster file'), new File([], 'empty.csv'));
  expect(screen.getByRole('alert')).toHaveTextContent('File is empty');
  expect(api.uploadRoster).not.toHaveBeenCalled();
});
it('shows progress then reconciles server cards after upload', async () => {
  vi.mocked(api.uploadRoster).mockImplementation(async (_file, progress) => { progress(70); return {} as never; });
  render(<MappingWorkspace />); await screen.findByRole('article', { name: 'Sheet Pending roster' });
  await userEvent.upload(screen.getByLabelText('Roster file'), new File(['NPI\n0123456789'], 'new.csv'));
  await waitFor(() => expect(workflow.listSheetCards).toHaveBeenCalledTimes(2));
  expect(api.uploadRoster).toHaveBeenCalledWith(expect.any(File), expect.any(Function), expect.any(AbortSignal), 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1');
});
it('distinguishes a retryable connection failure from a rejected file', async () => {
  vi.mocked(api.uploadRoster).mockRejectedValue(new Error('Upload failed. Check that the backend is running, then try again.'));
  render(<MappingWorkspace />); await screen.findByRole('article', { name: 'Sheet Pending roster' });
  await userEvent.upload(screen.getByLabelText('Roster file'), new File(['data'], 'new.csv'));
  expect(await screen.findByRole('alert')).toHaveTextContent('Upload Failed — Retry');
  expect(screen.getByRole('button', { name: 'Review / Retry' })).toBeEnabled();
});
it('provides retry after file-list failure', async () => {
  vi.mocked(workflow.listSheetCards).mockRejectedValueOnce(new Error('Connection lost'));
  render(<MappingWorkspace />); expect(await screen.findByRole('alert')).toHaveTextContent('Connection lost');
  await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
  expect(await screen.findByRole('article', { name: 'Sheet Pending roster' })).toBeVisible();
});
