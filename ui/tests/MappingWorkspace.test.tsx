import { render, screen, within, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import MappingWorkspace from '../src/MappingWorkspace';
import * as api from '../src/ingestionApi';
import { listOutputSchemas } from '../src/outputSchemaApi';
import type { StoredFile } from '../src/ingestionApi';
vi.mock('../src/ingestionApi', () => ({ listFiles: vi.fn(), uploadRoster: vi.fn() }));
vi.mock('../src/outputSchemaApi', () => ({ listOutputSchemas: vi.fn() }));
const pending: StoredFile = { source_file_id: 'file-1', original_filename: 'same.csv', file_type: 'csv', status: 'uploaded', output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1', source_lob: 'MEDICAID', extraction: { state: 'pending', sheet_id: null, sheet_name: null, revision: 0, header_row: null, header_count: 0, mapping_enabled: false, reason: 'Extract headers successfully before mapping.' } };
const extracted: StoredFile = { ...pending, source_file_id: 'file-2', status: 'parsed', extraction: { state: 'extracted', sheet_id: 'sheet-2', sheet_name: 'Roster', revision: 3, header_row: 2, header_count: 4, mapping_enabled: true, reason: null } };
beforeEach(() => {
  vi.resetAllMocks(); window.localStorage.clear(); window.history.replaceState(null, '', '#workspace');
  vi.mocked(listOutputSchemas).mockResolvedValue([{ output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1', source_lob: 'MEDICAID', schema_name: 'Provider Demographics', version: 1, active: true }]);
  vi.mocked(api.listFiles).mockResolvedValue([pending, extracted]);
});
it('shows context above stable cards and distinct extraction states', async () => {
  render(<MappingWorkspace />);
  const one = await screen.findByRole('article', { name: 'Uploaded file file-1' });
  const two = screen.getByRole('article', { name: 'Uploaded file file-2' });
  expect(screen.getByLabelText('LOB Output').compareDocumentPosition(one) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(within(one).getByRole('status')).toHaveTextContent('Pending');
  expect(within(one).getByRole('button', { name: 'Manual Mapping' })).toBeDisabled();
  expect(within(two).getByRole('status')).toHaveTextContent('Header Extracted');
  expect(within(two).getByRole('link', { name: 'Manual Mapping' })).toHaveAttribute('href', '#workspace?view=mapping&file=file-2&sheet=sheet-2&revision=3');
  expect(within(one).getByRole('link', { name: 'Header Detection' })).toHaveAttribute('href', '#workspace?view=headers&file=file-1');
  expect(screen.getAllByText('same.csv')).toHaveLength(2);
});
it('filters by output without mutating uploads', async () => {
  render(<MappingWorkspace />); await screen.findByText('Header Extracted', { exact: false });
  await userEvent.selectOptions(screen.getByLabelText('LOB Output'), '');
  await waitFor(() => expect(api.listFiles).toHaveBeenLastCalledWith('', expect.any(AbortSignal), 0));
  expect(api.uploadRoster).not.toHaveBeenCalled();
});
it('rejects empty and unsupported attempts without creating an upload', async () => {
  render(<MappingWorkspace />); await screen.findByRole('article', { name: 'Uploaded file file-1' });
  await userEvent.setup({ applyAccept: false }).upload(screen.getByLabelText('Roster file'), new File(['bad'], 'bad.xls'));
  expect(screen.getByRole('alert')).toHaveTextContent('File Rejected');
  expect(screen.getByRole('alert')).toHaveTextContent('Unsupported file type');
  await userEvent.upload(screen.getByLabelText('Roster file'), new File([], 'empty.csv'));
  expect(screen.getByRole('alert')).toHaveTextContent('File is empty');
  expect(api.uploadRoster).not.toHaveBeenCalled();
});
it('shows progress then reconciles server cards after upload', async () => {
  vi.mocked(api.uploadRoster).mockImplementation(async (_file, progress) => { progress(70); return {} as never; });
  render(<MappingWorkspace />); await screen.findByRole('article', { name: 'Uploaded file file-1' });
  await userEvent.upload(screen.getByLabelText('Roster file'), new File(['NPI\n0123456789'], 'new.csv'));
  await waitFor(() => expect(api.listFiles).toHaveBeenCalledTimes(2));
  expect(api.uploadRoster).toHaveBeenCalledWith(expect.any(File), expect.any(Function), expect.any(AbortSignal), 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1');
});
it('distinguishes a retryable connection failure from a rejected file', async () => {
  vi.mocked(api.uploadRoster).mockRejectedValue(new Error('Upload failed. Check that the backend is running, then try again.'));
  render(<MappingWorkspace />); await screen.findByRole('article', { name: 'Uploaded file file-1' });
  await userEvent.upload(screen.getByLabelText('Roster file'), new File(['data'], 'new.csv'));
  expect(await screen.findByRole('alert')).toHaveTextContent('Upload Failed — Retry');
  expect(screen.getByRole('button', { name: 'Review / Retry' })).toBeEnabled();
});
it('provides retry after file-list failure', async () => {
  vi.mocked(api.listFiles).mockRejectedValueOnce(new Error('Connection lost'));
  render(<MappingWorkspace />); expect(await screen.findByRole('alert')).toHaveTextContent('Connection lost');
  await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
  expect(await screen.findByRole('article', { name: 'Uploaded file file-1' })).toBeVisible();
});
