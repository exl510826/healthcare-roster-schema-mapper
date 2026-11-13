import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import HeaderDetection from '../src/HeaderDetection';
import * as api from '../src/ingestionApi';
import * as workflow from '../src/sheetWorkflowApi';
vi.mock('../src/sheetWorkflowApi', () => ({ getSheetCard: vi.fn(), headerAction: vi.fn() }));
import type { Preview, SourceFile, SourceHeader } from '../src/ingestionApi';
vi.mock('../src/ingestionApi', () => ({ getFile: vi.fn(), getPreview: vi.fn(), getHeaders: vi.fn(), extractRoster: vi.fn() }));
const file: SourceFile = {
  source_file_id: 'file-1', original_filename: 'synthetic.xlsx', file_type: 'xlsx',
  file_size_bytes: 1024, file_hash: 'abc', status: 'uploaded', sheets: [
    { source_sheet_id: 'sheet-1', sheet_name: 'Roster', sheet_index: 0, selected_header_row: null, is_selected: false },
    { source_sheet_id: 'sheet-2', sheet_name: 'Other', sheet_index: 1, selected_header_row: null, is_selected: false },
  ],
};
const preview: Preview = {
  suggested_header_row: 3, detection_status: 'confident', candidate_scores: [{ row_index: 3, score: 0.9 }],
  rows: [{ row_index: 0, values: ['Roster'] }, { row_index: 1, values: [] },
    { row_index: 2, values: ['Development only', '', '', '', ''] },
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
 vi.resetAllMocks(); window.localStorage.clear(); window.history.replaceState(null, '', '#workspace?view=headers&file=file-1');
 vi.mocked(workflow.getSheetCard).mockResolvedValue({ source_file_id: 'file-1', source_sheet_id: 'sheet-1', revision: 0, header_row: null, header_status: 'pending', state_version: 0, mapping_enabled: false, sheet_type_required: false } as never);
 vi.mocked(api.getFile).mockResolvedValue(file); vi.mocked(api.getPreview).mockResolvedValue(preview); vi.mocked(api.getHeaders).mockResolvedValue([]);
 vi.mocked(api.extractRoster).mockResolvedValue({ header_row: 3, headers, sampling_truncated: false, sampling_notice: 'Limited samples.' });
});
it('opens a file-specific preview without mapping or extraction', async () => {
 render(<HeaderDetection fileId="file-1" />);
 expect(await screen.findByRole('region', { name: 'Row preview' })).toBeVisible();
 expect(screen.queryByText('Manual Mapping', { exact: true })).not.toBeInTheDocument();
 expect(api.extractRoster).not.toHaveBeenCalled();
 expect(screen.queryByRole('heading', { name: 'Map your source columns' })).not.toBeInTheDocument();
});
it('never accepts an ambiguous header automatically', async () => {
 vi.mocked(api.getPreview).mockResolvedValue({ ...preview, detection_status: 'ambiguous' });
 render(<HeaderDetection fileId="file-1" />); await screen.findByText(/Ambiguous suggestion/);
 expect(screen.getByLabelText('Header row (starts at 1)')).toHaveValue(null);
 expect(screen.getByRole('button', { name: 'Extract Headers' })).toBeDisabled();
 await userEvent.click(screen.getByRole('button', { name: 'Use suggested row' }));
 expect(screen.getByRole('button', { name: 'Extract Headers' })).toBeEnabled();
});
it('explains ranking scores without showing them as probabilities', async () => {
 vi.mocked(api.getPreview).mockResolvedValue({ ...preview, candidate_scores: [{ row_index: 3, score: 0.9083, reasons: ['4 numbered column labels recognized.', '3 following rows look like records.'] }] });
 render(<HeaderDetection fileId="file-1" />);
 await userEvent.click(await screen.findByText('Header detection scores and reasons'));
 expect(screen.getByText('Row 4: 0.908')).toBeVisible();
 expect(screen.getByText('4 numbered column labels recognized.')).toBeVisible();
 expect(screen.getByText(/They are not probabilities/)).toBeVisible();
});
it('uses a saved confirmation without inventing a new score', async () => {
 vi.mocked(api.getPreview).mockResolvedValue({ ...preview, suggestion_source: 'confirmed_header', candidate_scores: [] });
 render(<HeaderDetection fileId="file-1" />);
 expect(await screen.findByText(/Reused from the database/)).toBeVisible();
 expect(screen.queryByText('Header detection scores and reasons')).not.toBeInTheDocument();
});
it('keeps extraction unconfirmed until explicit Save Header', async () => {
 render(<HeaderDetection fileId="file-1" />); await screen.findByRole('region', { name: 'Row preview' });
 vi.mocked(api.getFile).mockResolvedValue({ ...file, status: 'parsed', extraction: { state: 'extracted', sheet_id: 'sheet-1', sheet_name: 'Roster', revision: 1, header_row: 3, header_count: 5, mapping_enabled: true, reason: null }, sheets: file.sheets.map(s => ({ ...s, is_selected: s.source_sheet_id === 'sheet-1', selected_header_row: s.source_sheet_id === 'sheet-1' ? 3 : null, current_extraction_revision: s.source_sheet_id === 'sheet-1' ? 1 : 0 })) });
 vi.mocked(api.getHeaders).mockResolvedValue(headers);
 vi.mocked(workflow.getSheetCard).mockResolvedValue({ source_file_id: 'file-1', source_sheet_id: 'sheet-1', revision: 1, header_row: 3, header_status: 'extracted_unconfirmed', mapping_enabled: false, sheet_type_required: false, state_version: 0 } as never);
 await userEvent.click(screen.getByRole('button', { name: 'Extract Headers' }));
 expect(await screen.findByRole('button', { name: 'Save Header' })).toBeEnabled();
 expect(screen.queryByText('Manual Mapping', { exact: true })).not.toBeInTheDocument();
 expect(workflow.headerAction).not.toHaveBeenCalled();
 expect(api.extractRoster).toHaveBeenCalledWith('file-1','sheet-1',3,expect.any(AbortSignal),false,0);
 await userEvent.clear(screen.getByLabelText('Header row (starts at 1)'));
 await userEvent.type(screen.getByLabelText('Header row (starts at 1)'), '5');
 expect(screen.queryByText('Manual Mapping', { exact: true })).not.toBeInTheDocument();
 expect(screen.queryByRole('region', { name: 'Extracted headers' })).not.toBeInTheDocument();
});
it('shows actionable recoverable extraction failure and no false success', async () => {
 vi.mocked(api.extractRoster).mockRejectedValue(new Error('Cannot reach the backend.'));
 render(<HeaderDetection fileId="file-1" />); await screen.findByRole('region', { name: 'Row preview' });
 await userEvent.click(screen.getByRole('button', { name: 'Extract Headers' }));
 expect(await screen.findByRole('alert')).toHaveTextContent('Extraction Failed — Retry');
 expect(screen.getByRole('button', { name: 'Retry / Review' })).toBeEnabled();
 expect(screen.queryByText('Manual Mapping', { exact: true })).not.toBeInTheDocument();
});
it('keeps selected sheet in the route and reloads its preview', async () => {
 render(<HeaderDetection fileId="file-1" />); await screen.findByRole('region', { name: 'Row preview' });
 await userEvent.selectOptions(screen.getByLabelText('Worksheet'),'sheet-2');
 await waitFor(() => expect(api.getPreview).toHaveBeenLastCalledWith('file-1','sheet-2',null,expect.any(AbortSignal)));
 expect(window.location.hash).toContain('sheet=sheet-2');
});
