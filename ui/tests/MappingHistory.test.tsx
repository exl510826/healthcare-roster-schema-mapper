import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import MappingHistory from '../src/MappingHistory';
import * as api from '../src/historyApi';
import { catalogueRequest } from '../src/catalogueApi';
import type { AuditEvent, HistoryRecord } from '../src/historyApi';

vi.mock('../src/historyApi', async () => ({ ...await vi.importActual('../src/historyApi'), getHistory: vi.fn(), getHistoryDetail: vi.fn(), getHistoryEvents: vi.fn(), downloadHistory: vi.fn() }));
vi.mock('../src/catalogueApi', () => ({ catalogueRequest: vi.fn() }));

const record: HistoryRecord = {
  mapping_decision_id: 'mapping-1', source_header_id: 'header-1', source_file_id: 'file-1', source_sheet_id: 'sheet-1',
  original_filename: 'synthetic.csv', sheet_name: 'Roster', raw_header: 'Name', column_letter: 'A',
  standardized_col_id: 'member', standardized_col_name: 'MEMBER', lob_target_id: 'lob', lob_target_name: 'Demographics',
  status: 'approved', revision_number: 2, catalogue_version_id: 'catalogue-8', catalogue_version_number: 8,
  updated_at: '2026-10-16T12:00:00', reviewed_at: '2026-10-16T12:00:00', tier_used: 'manual', confidence: null,
  source_header_active: false, extraction_revision: 1, superseded_at: '2026-10-16T13:00:00',
};
const events: AuditEvent[] = [
  { audit_event_id: 'a1', operation_id: 'baseline-operation', event_type: 'mapping_baseline', actor_type: 'system', actor_id: null,
    created_at: '2026-10-16T11:00:00', before_state: null, after_state: { status: 'draft', revision_number: 1, catalogue_version_id: 'catalogue-8' }, metadata: { backfilled: true } },
  { audit_event_id: 'a2', operation_id: 'bulk-operation', event_type: 'mapping_approved', actor_type: 'user', actor_id: 'local_user',
    created_at: '2026-10-16T12:00:00', before_state: { status: 'draft', revision_number: 1 }, after_state: { status: 'approved', revision_number: 2 }, metadata: { bulk_operation: true, selected_count: 2 } },
];
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.getHistory).mockResolvedValue({ items: [record], total: 60, status_counts: { approved: 49, draft: 11 }, page: 1, page_size: 50, audit_boundary: 'Phase 5 onward' });
  vi.mocked(api.getHistoryDetail).mockResolvedValue(record);
  vi.mocked(api.getHistoryEvents).mockResolvedValue({ items: events, total: 2, page: 1, page_size: 50 });
  vi.mocked(api.downloadHistory).mockResolvedValue();
  vi.mocked(catalogueRequest).mockResolvedValue([{ catalogue_version_id: 'catalogue-8', version_number: 8 }]);
});

async function mount() { render(<MappingHistory />); await screen.findByRole('button', { name: 'View history mapping-1' }); }

it('renders decision summaries, revisions, superseded headers and newest-activity sorting', async () => {
  await mount();
  const table = screen.getByRole('region', { name: 'Mapping history records' });
  for (const text of ['synthetic.csv', 'Name', 'MEMBER', 'Demographics', 'Superseded source header', 'Version 8']) expect(within(table).getByText(text, { exact: true })).toBeVisible();
  expect(screen.getByText(/Newest activity first/)).toBeVisible();
  expect(screen.getByText(/Audit history is authoritative from Phase 5 onward/)).toBeVisible();
  expect(api.getHistory).toHaveBeenCalledWith(api.emptyHistoryFilters(), 1, 50, expect.any(AbortSignal));
});

it('sends all filters to the backend and resets pagination', async () => {
  await mount();
  const user = userEvent.setup();
  for (const [name, text] of [['Search by Roster ID', 'R1203'], ['Raw header search', 'Name'], ['Filename filter', 'synthetic'], ['Sheet filter', 'Roster'], ['Standard Column ID filter', 'member'], ['LOB target ID filter', 'lob']]) await user.type(screen.getByLabelText(name), text);
  const approved = within(screen.getByRole('group', { name: 'Decision history filters' })).getByRole('button', { name: 'Approved' });
  expect(approved).toHaveAccessibleDescription('49');
  await user.click(approved);
  expect(screen.getByLabelText('Status filter')).toHaveValue('approved');
  await user.selectOptions(screen.getByLabelText('Catalogue version filter'), 'catalogue-8');
  const { fireEvent } = await import('@testing-library/react');
  fireEvent.change(screen.getByLabelText('Updated from'), { target: { value: '2026-10-01' } });
  fireEvent.change(screen.getByLabelText('Updated through'), { target: { value: '2026-10-16' } });
  await waitFor(() => expect(api.getHistory).toHaveBeenLastCalledWith({ roster_id: 'R1203', raw_header: 'Name', filename: 'synthetic', sheet: 'Roster', status: 'approved', canonical_id: 'member', lob_target_id: 'lob', catalogue_version_id: 'catalogue-8', start_date: '2026-10-01', end_date: '2026-10-16' }, 1, 50, expect.any(AbortSignal)));
});

it('uses server-side pagination and bounded page sizes', async () => {
  await mount();
  await userEvent.click(screen.getByRole('button', { name: 'Next history page' }));
  await waitFor(() => expect(api.getHistory).toHaveBeenLastCalledWith(expect.anything(), 2, 50, expect.any(AbortSignal)));
  await userEvent.selectOptions(screen.getByLabelText('History page size'), '200');
  await waitFor(() => expect(api.getHistory).toHaveBeenLastCalledWith(expect.anything(), 1, 200, expect.any(AbortSignal)));
});

it('shows current decision, baseline boundary, grouped operations and field-level timeline diffs', async () => {
  await mount();
  await userEvent.click(screen.getByRole('button', { name: 'View history mapping-1' }));
  const details = await screen.findByRole('region', { name: 'Mapping history details' });
  expect(await within(details).findByText('Mapping Baseline')).toBeVisible();
  expect(within(details).getByText(/not an original creation event/)).toBeVisible();
  expect(within(details).getByText(/Grouped operation/)).toHaveTextContent('2 submitted mappings');
  expect(within(details).getByText('bulk-operation')).toBeVisible();
  expect(within(details).getByText('Mapping Approved')).toBeVisible();
  expect(within(details).getByRole('link', { name: 'Open current roster in workspace' })).toHaveAttribute('href', '#headers?view=headers&file=file-1&sheet=sheet-1');
  expect(within(details).queryByRole('button', { name: /restore|rollback|undo/i })).not.toBeInTheDocument();
  expect(within(details).getAllByText('draft').length).toBeGreaterThan(0);
  expect(within(details).getByText('approved')).toBeVisible();
});

it('renders loading, empty state and retry after an error', async () => {
  vi.mocked(api.getHistory).mockRejectedValue(new Error('History unavailable'));
  render(<MappingHistory />);
  expect(screen.getByRole('status')).toHaveTextContent('Loading mapping history');
  expect(await screen.findByRole('alert')).toHaveTextContent('History unavailable');
  vi.mocked(api.getHistory).mockResolvedValue({ items: [], total: 0, page: 1, page_size: 50, audit_boundary: '' });
  await userEvent.click(screen.getByRole('button', { name: 'Retry history' }));
  expect(await screen.findByText('No mapping sessions yet')).toBeVisible();
});

it('handles missing historical details gracefully', async () => {
  vi.mocked(api.getHistoryDetail).mockRejectedValue(new Error('Mapping history record was not found.'));
  await mount();
  await userEvent.click(screen.getByRole('button', { name: 'View history mapping-1' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('was not found');
  expect(screen.getByRole('button', { name: 'Retry history details' })).toBeVisible();
});

it('exports filtered CSV and JSON audit data', async () => {
  await mount();
  await userEvent.type(screen.getByLabelText('Filename filter'), 'synthetic');
  await waitFor(() => expect(api.getHistory).toHaveBeenLastCalledWith(expect.objectContaining({ filename: 'synthetic' }), 1, 50, expect.any(AbortSignal)));
  for (const format of ['csv', 'json']) {
    await userEvent.click(screen.getByRole('button', { name: `Export history ${format.toUpperCase()}` }));
    await waitFor(() => expect(api.downloadHistory).toHaveBeenLastCalledWith(expect.objectContaining({ filename: 'synthetic' }), format));
  }
});

it('builds readable diffs without unchanged fields', () => {
  expect(api.auditDiff(null, { confidence: null, reviewed_at: null })).toEqual([]);
  expect(api.auditDiff({ status: 'draft', revision_number: 1, confidence: null }, { status: 'approved', revision_number: 2, confidence: null })).toEqual([
    { key: 'status', before: 'draft', after: 'approved' }, { key: 'revision_number', before: 1, after: 2 },
  ]);
});
