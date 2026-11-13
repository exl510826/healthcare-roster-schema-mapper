import { render, screen, within, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import MappingWorkspace from '../src/MappingWorkspace';
import { listOutputSchemas } from '../src/outputSchemaApi';
import type { SheetCard } from '../src/sheetWorkflowApi';
import * as workflow from '../src/sheetWorkflowApi';
vi.mock('../src/sheetWorkflowApi', () => ({ listSheetCards: vi.fn() }));
vi.mock('../src/outputSchemaApi', () => ({ listOutputSchemas: vi.fn() }));
const pending: SheetCard = { source_file_id: 'file-1', source_sheet_id: 'sheet-1', parent_filename: 'same.csv', display_filename: 'same.csv', sheet_name: 'Pending roster', sheet_type: null, sheet_type_required: false, source_lob: 'MEDICAID', output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1', header_status: 'pending', mapping_enabled: false, revision: 0, header_row: null, header_count: 0, rejection_reason: null, state_version: 0, mapping: null };
const extracted: SheetCard = { ...pending, source_file_id: 'file-2', source_sheet_id: 'sheet-2', sheet_name: 'Saved roster', header_status: 'headers_saved', mapping_enabled: true, revision: 3, header_row: 2, header_count: 4 };
beforeEach(() => {
  vi.resetAllMocks(); window.localStorage.clear(); window.history.replaceState(null, '', '#workspace');
  vi.mocked(listOutputSchemas).mockResolvedValue([{ output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1', source_lob: 'MEDICAID', schema_name: 'Provider Demographics', version: 1, active: true }]);
  vi.mocked(workflow.listSheetCards).mockResolvedValue({ cards: [pending, extracted], has_more: false });
});
it('shows processing milestones and links to separate phase pages', async () => {
  render(<MappingWorkspace />);
  const pendingCard = await screen.findByRole('article', { name: 'Processing sheet Pending roster' });
  const savedCard = screen.getByRole('article', { name: 'Processing sheet Saved roster' });
  expect(within(pendingCard).getByText('○ Mapping Locked')).toBeVisible();
  expect(within(savedCard).getByText('◷ Ready for Mapping')).toBeVisible();
  expect(within(savedCard).getByRole('link', { name: 'Start Mapping' })).toHaveAttribute('href', '#history?view=mapping&file=file-2&sheet=sheet-2&revision=3');
  expect(screen.queryByLabelText('Roster file')).not.toBeInTheDocument();
  expect(screen.queryByRole('link', { name: 'Header Excel' })).not.toBeInTheDocument();
});
it('refreshes completed stage metrics without starting a mapping job', async () => {
  render(<MappingWorkspace />); await screen.findByRole('article', { name: 'Processing sheet Saved roster' });
  vi.mocked(workflow.listSheetCards).mockResolvedValue({ cards: [{ ...extracted, mapping: { run_id: 'r', mapping_revision: 1, status: 'approved', metrics: { total: 4, processed: 4, resolved: 4, unresolved: 0, failed: 0, final_sources: { jev: 4 }, attempts: { jev_attempted: 1, qwen_attempted: 0 } } } }], has_more: false });
  await userEvent.click(screen.getByRole('button', { name: 'Refresh status' }));
  expect(await screen.findByText('✓ Mapping Approved')).toBeVisible();
  expect(screen.getByText('✓ Approved Metrics / Exports')).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'View Stage Metrics' }));
  expect(screen.getByRole('region', { name: 'Stage metrics' })).toHaveTextContent('JEV: 4');
  await userEvent.selectOptions(screen.getByLabelText('Processing stage'), 'headers');
  await waitFor(() => expect(screen.queryByRole('article')).not.toBeInTheDocument());
});

it('keeps loaded cards when refresh fails and clears the warning on recovery', async () => {
  vi.mocked(workflow.listSheetCards).mockRejectedValueOnce(new Error('Temporary database error'));
  render(<MappingWorkspace />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Could not refresh Mapping Workspace');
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
