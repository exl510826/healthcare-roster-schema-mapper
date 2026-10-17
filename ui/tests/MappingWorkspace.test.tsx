import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import MappingWorkspace from '../src/MappingWorkspace';
import * as api from '../src/ingestionApi';
import type { Preview, SourceFile, SourceHeader } from '../src/ingestionApi';

vi.mock('../src/ingestionApi', () => ({
  uploadRoster: vi.fn(), getFile: vi.fn(), getPreview: vi.fn(), getHeaders: vi.fn(), extractRoster: vi.fn(),
}));

const file: SourceFile = {
  source_file_id: 'file-1', original_filename: 'synthetic.xlsx', file_type: 'xlsx',
  file_size_bytes: 1024, file_hash: 'abc', status: 'uploaded', sheets: [
    { source_sheet_id: 'sheet-1', sheet_name: 'Roster', sheet_index: 0, selected_header_row: null, is_selected: false },
    { source_sheet_id: 'sheet-2', sheet_name: 'Other', sheet_index: 1, selected_header_row: null, is_selected: false },
  ],
};
const preview: Preview = {
  suggested_header_row: 3, detection_status: 'confident', candidate_scores: [{ row_index: 3, score: 0.9 }],
  rows: [{ row_index: 2, values: ['Development only', '', '', '', ''] },
    { row_index: 3, values: [' Name ', 'Address', 'Address', '', 'DOB'] },
    { row_index: 4, values: ['Synthetic One', 'A', 'B', 'Context', '1990-01-02'] }],
  available_rows: 5, max_header_row: 9999, column_count: 5, preview_max_columns: 30, rows_truncated: false,
};
const headers: SourceHeader[] = [' Name ', 'Address', 'Address', '', 'DOB'].map((raw_header, index) => ({
  source_header_id: `header-${index}`, source_sheet_id: 'sheet-1', column_index: index,
  column_letter: String.fromCharCode(65 + index), raw_header, normalized_header: raw_header.trim().toLowerCase(),
  inferred_data_type: 'string', sample_values: ['Synthetic sample'], neighbor_headers: { left: null, right: null },
}));

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.uploadRoster).mockResolvedValue(file);
  vi.mocked(api.getFile).mockResolvedValue(file);
  vi.mocked(api.getPreview).mockResolvedValue(preview);
  vi.mocked(api.getHeaders).mockResolvedValue([]);
  vi.mocked(api.extractRoster).mockResolvedValue({ header_row: 3, headers, sampling_truncated: false, sampling_notice: 'Limited samples.' });
});

async function upload() {
  await userEvent.upload(screen.getByLabelText('Roster file'), new File(['synthetic'], 'synthetic.xlsx'));
  await screen.findByText(/Suggested header: row 4/);
}

it('renders the file picker and initial state', () => {
  render(<MappingWorkspace />);
  expect(screen.getByLabelText('Roster file')).toHaveAttribute('accept', '.xlsx,.csv');
  expect(screen.getByText('Inspect first. Map with context.')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Extract Headers' })).not.toBeInTheDocument();
});

it('rejects unsupported files without calling upload', async () => {
  render(<MappingWorkspace />);
  await userEvent.setup({ applyAccept: false }).upload(screen.getByLabelText('Roster file'), new File(['old'], 'old.xls'));
  expect(screen.getByRole('alert')).toHaveTextContent('Unsupported file type');
  expect(api.uploadRoster).not.toHaveBeenCalled();
});

it('shows upload progress while a request is pending', async () => {
  vi.mocked(api.uploadRoster).mockImplementation((_file, progress) => { progress(50); return new Promise(() => {}); });
  render(<MappingWorkspace />);
  await userEvent.upload(screen.getByLabelText('Roster file'), new File(['synthetic'], 'synthetic.csv'));
  expect(screen.getByRole('status')).toHaveTextContent('Uploading file');
  expect(screen.getByRole('progressbar')).toHaveAttribute('value', '50');
});

it('shows parsing feedback after upload completes', async () => {
  vi.mocked(api.uploadRoster).mockImplementation((_file, progress) => { progress(100); return new Promise(() => {}); });
  render(<MappingWorkspace />);
  await userEvent.upload(screen.getByLabelText('Roster file'), new File(['synthetic'], 'synthetic.csv'));
  expect(screen.getByRole('status')).toHaveTextContent('Validating and parsing file');
});

it('shows an actionable upload failure', async () => {
  vi.mocked(api.uploadRoster).mockRejectedValue(new Error('Workbook is corrupt. Re-save as .xlsx.'));
  render(<MappingWorkspace />);
  await userEvent.upload(screen.getByLabelText('Roster file'), new File(['broken'], 'bad.xlsx'));
  expect(await screen.findByRole('alert')).toHaveTextContent('Workbook is corrupt');
});

it('shows metadata, sheet choices, preview and suggested row', async () => {
  render(<MappingWorkspace />); await upload();
  expect(screen.getByText('synthetic.xlsx')).toBeVisible();
  expect(screen.getByLabelText('Header row (starts at 1)')).toHaveValue(4);
  expect(screen.getByRole('region', { name: 'Row preview' })).toHaveTextContent('Development only');
  await userEvent.selectOptions(screen.getByLabelText('Worksheet'), 'sheet-2');
  expect(api.getPreview).toHaveBeenLastCalledWith('file-1', 'sheet-2', null, expect.any(AbortSignal));
});

it('displays extracted duplicates separately and labels a blank without renaming it', async () => {
  render(<MappingWorkspace />); await upload();
  await userEvent.click(screen.getByRole('button', { name: 'Extract Headers' }));
  const region = await screen.findByRole('region', { name: 'Extracted headers' });
  expect(within(region).getAllByRole('cell', { name: 'Address' })).toHaveLength(2);
  expect(within(region).getByText('[Blank column 4]')).toBeVisible();
  expect(within(region).getByText('Index 0')).toBeVisible();
  expect(within(region).getAllByText('Synthetic sample')).toHaveLength(5);
  expect(api.extractRoster).toHaveBeenCalledWith('file-1', 'sheet-1', 3, expect.any(AbortSignal));
});

it('hides stale headers after a manual row change and keeps the saved state on failure', async () => {
  render(<MappingWorkspace />); await upload();
  await userEvent.click(screen.getByRole('button', { name: 'Extract Headers' }));
  await screen.findByRole('region', { name: 'Extracted headers' });
  fireEvent.change(screen.getByLabelText('Header row (starts at 1)'), { target: { value: '5' } });
  expect(screen.queryByRole('region', { name: 'Extracted headers' })).not.toBeInTheDocument();
  expect(screen.getByRole('alert')).toHaveTextContent('Previous results are hidden');
  vi.mocked(api.extractRoster).mockRejectedValue(new Error('The selected row is blank.'));
  await userEvent.click(screen.getByRole('button', { name: 'Re-extract headers' }));
  expect(await screen.findByText('The selected row is blank.')).toBeVisible();
  fireEvent.change(screen.getByLabelText('Header row (starts at 1)'), { target: { value: '4' } });
  expect(screen.getByRole('region', { name: 'Extracted headers' })).toBeVisible();
});

it('requires an explicit row choice when detection is ambiguous', async () => {
  vi.mocked(api.getPreview).mockResolvedValue({ ...preview, detection_status: 'ambiguous' });
  render(<MappingWorkspace />); await upload();
  expect(screen.getByRole('button', { name: 'Extract Headers' })).toBeDisabled();
  expect(screen.getByText(/Ambiguous suggestion/)).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Use suggested row' }));
  expect(screen.getByLabelText('Header row (starts at 1)')).toHaveValue(4);
  expect(screen.getByRole('button', { name: 'Extract Headers' })).toBeEnabled();
});

it('shows an empty preview without trusting a missing candidate', async () => {
  vi.mocked(api.getPreview).mockResolvedValue({ ...preview, rows: [], suggested_header_row: null, detection_status: 'no_candidate' });
  render(<MappingWorkspace />);
  await userEvent.upload(screen.getByLabelText('Roster file'), new File(['synthetic'], 'synthetic.xlsx'));
  expect(await screen.findByText('No header candidate found.')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Extract Headers' })).toBeDisabled();
});

it('accepts a dropped CSV file and can reopen a persisted file URL', async () => {
  render(<MappingWorkspace />);
  fireEvent.drop(screen.getByRole('region', { name: 'Start with a roster file' }), {
    dataTransfer: { files: [new File(['Name\nSynthetic'], 'roster.csv')] },
  });
  await screen.findByText('synthetic.xlsx');
  expect(api.uploadRoster).toHaveBeenCalled();
  expect(window.location.hash).toContain('file=file-1');
});

it('reopens stored metadata and headers on refresh', async () => {
  window.location.hash = 'workspace?file=file-1';
  vi.mocked(api.getFile).mockResolvedValue({ ...file, status: 'parsed', sheets: [{ ...file.sheets[0], is_selected: true, selected_header_row: 3 }] });
  vi.mocked(api.getHeaders).mockResolvedValue(headers);
  render(<MappingWorkspace />);
  expect(await screen.findByRole('region', { name: 'Extracted headers' })).toBeVisible();
  expect(api.getFile).toHaveBeenCalledWith('file-1', expect.any(AbortSignal));
  expect(screen.getByLabelText('Header row (starts at 1)')).toHaveValue(4);
});
