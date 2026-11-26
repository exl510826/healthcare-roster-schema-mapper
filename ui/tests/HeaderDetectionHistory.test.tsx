import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import HeaderDetectionHistory from '../src/HeaderDetectionHistory';
import SheetWorkList from '../src/SheetWorkList';
import { listSheetCards } from '../src/sheetWorkflowApi';
import type { SheetCard } from '../src/sheetWorkflowApi';

vi.mock('../src/sheetWorkflowApi', async importOriginal => ({ ...await importOriginal<typeof import('../src/sheetWorkflowApi')>(), listSheetCards: vi.fn() }));

const pending: SheetCard = { source_file_id: 'file-1', source_sheet_id: 'sheet-1', parent_filename: 'pending.csv', display_filename: 'pending.csv', sheet_name: 'Pending roster', sheet_type: null, sheet_type_required: false, source_lob: 'MEDICAID', output_schema_id: 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1', header_status: 'pending', mapping_enabled: false, revision: 0, header_row: null, header_count: 0, rejection_reason: null, state_version: 0, mapping: null };
const saved: SheetCard = { ...pending, source_file_id: 'file-2', source_sheet_id: 'sheet-2', display_filename: 'saved.csv', sheet_name: 'Saved roster', header_status: 'headers_saved', mapping_enabled: true, revision: 3, header_row: 2, header_count: 4 };
const approved: SheetCard = { ...saved, source_sheet_id: 'sheet-3', sheet_name: 'Approved roster', mapping: { run_id: 'r-3', mapping_revision: 1, status: 'approved' } };
const rejected: SheetCard = { ...pending, source_sheet_id: 'sheet-4', sheet_name: 'Rejected roster', header_status: 'rejected', rejection_reason: 'Wrong workbook' };

beforeEach(() => {
  vi.resetAllMocks(); window.history.replaceState(null, '', '#workspace');
  vi.mocked(listSheetCards).mockResolvedValue({ cards: [pending, saved, approved, rejected], has_more: false });
});

it('keeps header history focused on saved headers and rejected sheets', async () => {
  render(<HeaderDetectionHistory />);
  const savedCard = await screen.findByRole('article', { name: 'Sheet Saved roster' });
  expect(within(savedCard).getByRole('link', { name: 'Headers Excel' })).toHaveAttribute('href', '/api/files/file-2/sheets/sheet-2/workflow/headers-export?revision=3&format=xlsx');
  expect(screen.getByRole('article', { name: 'Sheet Rejected roster' })).toHaveTextContent('Wrong workbook');
  expect(screen.queryByRole('article', { name: 'Sheet Pending roster' })).not.toBeInTheDocument();
  expect(screen.queryByLabelText('Roster file')).not.toBeInTheDocument();
  expect(screen.queryByRole('link', { name: 'Start Mapping' })).not.toBeInTheDocument();
  const rejectedMetric = screen.getByRole('button', { name: 'Sheets rejected' });
  expect(rejectedMetric).toHaveAccessibleDescription('1');
  await userEvent.click(rejectedMetric);
  expect(screen.getByRole('combobox', { name: 'Header status' })).toHaveValue('rejected');
  expect(screen.getAllByRole('article')).toHaveLength(1);
  await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Header status' }), 'headers_saved');
  expect(screen.getByRole('button', { name: 'Headers saved' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.queryByRole('article', { name: 'Sheet Rejected roster' })).not.toBeInTheDocument();
});

it('shows only pending sheets in Review Headers and only confirmed, active work in Map Columns', async () => {
  const headerQueue = render(<SheetWorkList mode="headers" />);
  const card = await screen.findByRole('article', { name: 'Sheet Pending roster' });
  expect(within(card).getByRole('link', { name: 'Review Sheet Headers' })).toHaveAttribute('href', '#headers?view=headers&file=file-1&sheet=sheet-1');
  expect(screen.getAllByRole('article')).toHaveLength(1);
  headerQueue.unmount();
  render(<SheetWorkList mode="mapping" />);
  const savedCard = await screen.findByRole('article', { name: 'Sheet Saved roster' });
  expect(within(savedCard).getByRole('link', { name: 'Start Mapping' })).toHaveAttribute('href', '#mapping?view=mapping&file=file-2&sheet=sheet-2&revision=3');
  expect(screen.getAllByRole('article')).toHaveLength(1);
});

it('can refresh a queue after a connection failure', async () => {
  vi.mocked(listSheetCards).mockRejectedValueOnce(new Error('Connection lost'));
  render(<SheetWorkList mode="headers" />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Connection lost');
  await userEvent.click(screen.getByRole('button', { name: 'Refresh sheets' }));
  expect(await screen.findByRole('article', { name: 'Sheet Pending roster' })).toBeVisible();
});
