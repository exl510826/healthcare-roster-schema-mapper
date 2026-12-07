import { render, screen, within, waitFor } from '@testing-library/react';
import { useState } from 'react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import FileLifecycle from '../src/FileLifecycle';
import ProcessFile from '../src/ProcessFile';
import { listOutputSchemas } from '../src/outputSchemaApi';
import { uploadRoster, type SourceFile } from '../src/ingestionApi';
import type { SheetCard } from '../src/sheetWorkflowApi';
import * as workflow from '../src/sheetWorkflowApi';
vi.mock('../src/sheetWorkflowApi', () => ({ listSheetCards: vi.fn(), listRosterCounts: vi.fn() }));
vi.mock('../src/outputSchemaApi', async importOriginal => ({ ...await importOriginal<typeof import('../src/outputSchemaApi')>(), listOutputSchemas: vi.fn() }));
vi.mock('../src/ingestionApi', () => ({ uploadRoster: vi.fn() }));
const pending: SheetCard = { source_file_id: 'file-1', source_sheet_id: 'sheet-1', parent_filename: 'same.csv', display_filename: 'same.csv', sheet_name: 'Pending roster', sheet_type: null, sheet_type_required: false, source_lob: 'MEDICAID', output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1', header_status: 'pending', mapping_enabled: false, revision: 0, header_row: null, header_count: 0, rejection_reason: null, state_version: 0, mapping: null };
const extracted: SheetCard = { ...pending, source_file_id: 'file-2', source_sheet_id: 'sheet-2', sheet_name: 'Saved roster', header_status: 'headers_saved', mapping_enabled: true, revision: 3, header_row: 2, header_count: 4 };
beforeEach(() => {
  vi.resetAllMocks(); window.localStorage.clear(); window.history.replaceState(null, '', '#workspace');
  vi.mocked(listOutputSchemas).mockResolvedValue([{ output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1', source_lob: 'MEDICAID', schema_name: 'Provider Demographics', version: 1, active: true }]);
  vi.mocked(workflow.listSheetCards).mockResolvedValue({ cards: [pending, extracted], has_more: false });
  vi.mocked(workflow.listRosterCounts).mockResolvedValue([]);
});
it('shows processing milestones and links to separate phase pages', async () => {
  render(<FileLifecycle />);
  const pendingCard = await screen.findByRole('article', { name: 'Processing sheet Pending roster' });
  const savedCard = screen.getByRole('article', { name: 'Processing sheet Saved roster' });
  expect(within(pendingCard).getByText('○ Mapping Locked')).toBeVisible();
  expect(within(savedCard).getByText('◷ Ready for Mapping')).toBeVisible();
  expect(within(savedCard).getByRole('link', { name: 'Start Mapping' })).toHaveAttribute('href', '#mapping?view=mapping&file=file-2&sheet=sheet-2&revision=3');
  expect(screen.queryByLabelText('Roster file')).not.toBeInTheDocument();
  expect(screen.getByRole('combobox', { name: 'Search by' })).toHaveValue('roster_id');
  expect(screen.queryByRole('link', { name: 'Header Excel' })).not.toBeInTheDocument();
});
it('refreshes completed stage metrics without starting a mapping job', async () => {
  render(<FileLifecycle />); await screen.findByRole('article', { name: 'Processing sheet Saved roster' });
  vi.mocked(workflow.listSheetCards).mockResolvedValue({ cards: [{ ...extracted, mapping: { run_id: 'r', mapping_revision: 1, status: 'approved', metrics: { total: 4, processed: 4, resolved: 4, unresolved: 0, failed: 0, final_sources: { jev: 4 }, attempts: { jev_attempted: 1, qwen_attempted: 0 } } } }], has_more: false });
  await userEvent.click(screen.getByRole('button', { name: 'Refresh status' }));
  expect(await screen.findByText('✓ Mapping Approved')).toBeVisible();
  expect(screen.getByText('✓ Approved Metrics / Exports')).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'View Stage Metrics' }));
  expect(screen.getByRole('region', { name: 'Stage metrics' })).toHaveTextContent('JEV: 4');
  const quickFilters = within(screen.getByRole('group', { name: 'File progress filters' }));
  const approvedMetric = quickFilters.getByRole('button', { name: 'Mappings approved' });
  expect(approvedMetric).toHaveAccessibleDescription('1');
  await userEvent.click(approvedMetric);
  expect(approvedMetric).toHaveAttribute('aria-pressed', 'true');
  await userEvent.click(quickFilters.getByRole('button', { name: 'Needs attention' }));
  await waitFor(() => expect(screen.queryByRole('article')).not.toBeInTheDocument());
  expect(approvedMetric).toHaveAttribute('aria-pressed', 'false');
  await userEvent.click(quickFilters.getByRole('button', { name: 'Sheets on this page' }));
  expect(screen.getByRole('article')).toBeVisible();
});

it('keeps loaded cards when refresh fails and clears the warning on recovery', async () => {
  vi.mocked(workflow.listSheetCards).mockRejectedValueOnce(new Error('Temporary database error'));
  render(<FileLifecycle />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Could not refresh file progress');
  expect(screen.queryByText(/No matching sheets/)).not.toBeInTheDocument();
  const user = userEvent.setup();
  await user.click(screen.getByRole('button', { name: 'Refresh status' }));
  const card = await screen.findByRole('article', { name: 'Processing sheet Saved roster' });
  vi.mocked(workflow.listSheetCards).mockRejectedValueOnce(new Error('Temporary database error'));
  await user.click(screen.getByRole('button', { name: 'Refresh status' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Showing the last loaded status');
  expect(card).toBeVisible();
  await user.click(screen.getByRole('button', { name: 'Refresh status' }));
  await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument());
  expect(card).toBeVisible();
});

it('uploads with the chosen format and links directly to the new roster’s headers', async () => {
  vi.mocked(listOutputSchemas).mockResolvedValue([
    { output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1', source_lob: 'MEDICAID', schema_name: 'Provider Demographics', version: 1, active: true },
    { output_schema_id: 'MEDICARE_V1', source_lob: 'MEDICARE', schema_name: 'Medicare Provider Roster', version: 1, active: true },
    { output_schema_id: 'DENTAL_V1', source_lob: 'DENTAL', schema_name: 'Dental Provider Roster', version: 1, active: true },
  ]);
  vi.mocked(uploadRoster).mockResolvedValue({ source_file_id: 'new-file', original_filename: 'new.csv' } as never);
  function UploadWorkspace() {
    const [uploaded, setUploaded] = useState<SourceFile | null>(null);
    return <ProcessFile uploaded={uploaded} setUploaded={setUploaded} />;
  }
  render(<UploadWorkspace />);
  const firstStep = screen.getByRole('region', { name: 'Choose Output Format' });
  const secondStep = screen.getByRole('region', { name: 'Select a File to Map' });
  expect(firstStep.compareDocumentPosition(secondStep) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  await waitFor(() => expect(within(firstStep).getByRole('combobox', { name: 'Output format' })).toHaveValue('MEDICAID_PROVIDER_DEMOGRAPHICS_V1'));
  expect(screen.getAllByRole('combobox')).toHaveLength(1);
  const user = userEvent.setup({ applyAccept: false });
  expect(within(firstStep).getByRole('option', { name: 'Dental Provider Roster' })).toBeInTheDocument();
  await user.selectOptions(within(firstStep).getByRole('combobox', { name: 'Output format' }), 'MEDICARE_V1');
  await user.upload(screen.getByLabelText('Roster file'), new File(['bad'], 'bad.xls'));
  expect(await screen.findByRole('alert')).toHaveTextContent('unsupported file type');
  expect(uploadRoster).not.toHaveBeenCalled();
  await user.upload(screen.getByLabelText('Roster file'), new File(['NPI\n1111111111'], 'new.csv'));
  expect(await screen.findByRole('link', { name: 'Review uploaded headers' })).toHaveAttribute('href', '#headers?view=headers&file=new-file');
  expect(uploadRoster).toHaveBeenCalledWith(expect.any(File), expect.any(Function), expect.any(AbortSignal), 'MEDICARE_V1');
  expect(screen.queryByRole('link', { name: 'View File Lifecycle' })).not.toBeInTheDocument();
  expect(workflow.listSheetCards).not.toHaveBeenCalled();
});
