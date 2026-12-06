import { evaluatePolicy } from '../src/policyApi';
import { getLobDefault } from '../src/reasoningApi';
import { fireEvent, render, screen, within, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import ManualMapping from '../src/ManualMapping';
import * as api from '../src/mappingApi';
import type { MappingData } from '../src/mappingApi';
import useMappingNavigation from '../src/useMappingNavigation';

vi.mock('../src/reasoningApi', () => ({ getLobDefault: vi.fn(), reasonHeader: vi.fn() }));
vi.mock('../src/policyApi', async importOriginal => ({ ...await importOriginal<typeof import('../src/policyApi')>(), evaluatePolicy: vi.fn() }));
vi.mock('../src/mappingApi', () => ({ getMapping: vi.fn(), saveMappings: vi.fn(), downloadMappings: vi.fn() }));

const data: MappingData = {
  headers: [' Name ', 'Address', 'Address', ''].map((raw_header, index) => ({
    source_header_id: `header-${index}`, source_sheet_id: 'sheet-1', column_index: index,
    column_letter: String.fromCharCode(65 + index), raw_header,
    normalized_header: raw_header.trim().toLowerCase(), inferred_data_type: 'string',
    sample_values: ['Synthetic context'], neighbor_headers: { left: index ? 'Left raw' : null, right: 'Right raw' },
  })), decisions: [],
  canonical_columns: [
    { canonical_id: 'first', canonical_name: 'FIRST_NAME', description: 'Synthetic given-name concept', domain: 'Demographics', data_type: 'string', active: true, is_synthetic: true, default_lob_target_id: 'demographics', created_at: '', updated_at: '' },
    { canonical_id: 'last', canonical_name: 'LAST_NAME', description: 'Synthetic family-name concept', domain: 'Demographics', data_type: 'string', active: true, is_synthetic: true, default_lob_target_id: 'demographics', created_at: '', updated_at: '' },
  ],
  lob_targets: [{ lob_target_id: 'demographics', lob_target_name: 'Demographics', lob: 'Demographics', entity: null, state: null, active: true, is_synthetic: true, created_at: '', updated_at: '' }],
};

beforeEach(() => {
  vi.mocked(evaluatePolicy).mockImplementation(async (_file, _sheet, decisions) => decisions.map(item => ({ source_header_id: item.source_header_id, policy_version_id: 'test-policy', policy_outcome: 'eligible', calibrated_confidence: 1, raw_confidence: null, confidence_reason: 'Synthetic calibrated policy fixture', guardrails: [] })));
  vi.mocked(getLobDefault).mockResolvedValue({ default_lob_target_id: 'demographics', allowed_lob_target_ids: ['demographics'], lob_default_warning: null });
  vi.mocked(getLobDefault).mockResolvedValue({ default_lob_target_id: 'demographics', allowed_lob_target_ids: ['demographics'], lob_default_warning: null });
  vi.mocked(api.getMapping).mockResolvedValue(data);
  vi.mocked(api.saveMappings).mockImplementation(async (_file, _sheet, decisions) => ({
    ...data, decisions: decisions.map(input => ({ ...input, mapping_decision_id: `decision-${input.source_header_id}`,
      tier_used: 'manual', reasoning_summary: input.status === 'no_mapping' ? 'User selected NO_VALID_MAPPING.' : 'Manually selected by user.',
      confidence: null, reviewed_at: input.status === 'approved' ? '2026-10-16T00:00:00' : null,
      standardized_col_name: input.standardized_col_id, lob_target_name: input.lob_target_id,
    })),
  }));
  vi.mocked(api.downloadMappings).mockResolvedValue(undefined);
});

async function mount() {
  render(<ManualMapping fileId="file-1" sheetId="sheet-1" />);
  await screen.findByRole('row', { name: 'Mapping column A' });
}

it('preserves separate historical names for inactive mappings saved under different catalogue versions', async () => {
  vi.mocked(api.getMapping).mockResolvedValue({ ...data, canonical_columns: [], lob_targets: [], decisions: [0, 1].map(index => ({
    mapping_decision_id: `saved-${index}`, source_header_id: `header-${index}`, standardized_col_id: 'inactive', lob_target_id: 'oldlob',
    standardized_col_name: `Historical name ${index}`, lob_target_name: `Historical LOB ${index}`,
    status: 'draft', tier_used: 'manual', reasoning_summary: 'Manually selected by user.', confidence: null, reviewed_at: null,
    catalogue_version_id: `version-${index}`, catalogue_version_number: index + 1,
  })) });
  await mount();
  expect(within(row('A')).getByRole('option', { name: 'Historical name 0 (inactive)' })).toBeDisabled();
  expect(within(row('B')).getByRole('option', { name: 'Historical name 1 (inactive)' })).toBeDisabled();
  expect(within(row('B')).getByRole('option', { name: 'Historical LOB 1 (inactive)' })).toBeDisabled();
  expect(within(row('C')).queryByRole('option', { name: /Historical/ })).not.toBeInTheDocument();
  await userEvent.click(within(row('B')).getByRole('button', { name: 'Details B' }));
  expect(screen.getByRole('region', { name: 'Mapping details' })).toHaveTextContent('Historical name 1');
});
const row = (letter: string) => screen.getByRole('row', { name: `Mapping column ${letter}` });
async function map(letter: string, canonical = 'first') {
  await userEvent.selectOptions(within(row(letter)).getByLabelText(`Standard column ${letter}`, { exact: true }), canonical);
  await userEvent.selectOptions(within(row(letter)).getByLabelText(`LOB ${letter}`, { exact: true }), 'demographics');
  await waitFor(() => expect(within(row(letter)).getByRole('button', { name: `Approve ${letter}` })).toBeEnabled());
}

it('renders required columns, read-only raw values, positional ordering and separate duplicates/blanks', async () => {
  await mount();
  for (const name of ['Raw Col', 'Standard Column', 'LOB Target', 'Tier Used', 'Reasoning', 'Status']) {
    expect(screen.getByRole('columnheader', { name })).toBeVisible();
  }
  expect(screen.getAllByRole('row').slice(1).map(element => element.getAttribute('data-header-id'))).toEqual(['header-0', 'header-1', 'header-2', 'header-3']);
  expect(within(row('B')).getByText('Address', { exact: true })).toBeVisible();
  expect(within(row('C')).getByText('Address', { exact: true })).toBeVisible();
  expect(within(row('D')).getByText('[Blank column D]')).toBeVisible();
  expect(within(row('A')).queryByRole('textbox', { name: /Raw/ })).not.toBeInTheDocument();
});

it('offers canonical dropdown choices with keyword search and displays metadata', async () => {
  await mount();
  expect(within(row('A')).getByLabelText('Search Standard column A')).toBeEnabled();
  expect(within(row('A')).getByRole('option', { name: 'LAST_NAME' })).toBeInTheDocument();
  expect(within(row('A')).getByRole('option', { name: 'FIRST_NAME' })).toBeInTheDocument();
  await map('A', 'last');
  expect(within(row('A')).getByText(/Synthetic family-name concept/)).toBeVisible();
  expect(api.saveMappings).not.toHaveBeenCalled();
});

it('supports explicit NO_VALID_MAPPING and clears/disables LOB', async () => {
  await mount(); await map('A');
  await userEvent.selectOptions(within(row('A')).getByLabelText('Standard column A', { exact: true }), 'NO_VALID_MAPPING');
  expect(within(row('A')).getByLabelText('LOB A', { exact: true })).toBeDisabled();
  expect(within(row('A')).getByLabelText('LOB A', { exact: true })).toHaveValue('');
  expect(within(row('A')).getByText('No Mapping', { exact: true })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(api.saveMappings).toHaveBeenCalledWith('file-1', 'sheet-1', [expect.objectContaining({ source_header_id: 'header-0', standardized_col_id: null, lob_target_id: null, status: 'no_mapping', revision_number: 0 })]);
});

it('saves a dirty batch only after the explicit Save action', async () => {
  await mount(); await map('B'); await map('C', 'last');
  expect(screen.getByText('2 unsaved row(s)')).toBeVisible();
  expect(api.saveMappings).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  await screen.findByText(/Saved mappings\./);
  expect(vi.mocked(api.saveMappings).mock.calls[0][2]).toHaveLength(2);
  expect(within(row('B')).getByLabelText('Standard column B', { exact: true })).toHaveValue('first');
  expect(within(row('C')).getByLabelText('Standard column C', { exact: true })).toHaveValue('last');
  expect(screen.getByRole('button', { name: 'Save mappings' })).toBeDisabled();
});

it('retains unsaved selections and dirty state after save failure', async () => {
  vi.mocked(api.saveMappings).mockRejectedValue(new Error('Database unavailable. Try again.'));
  await mount(); await map('A');
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Database unavailable');
  expect(within(row('A')).getByLabelText('Standard column A', { exact: true })).toHaveValue('first');
  expect(screen.getByText('1 unsaved row(s)')).toBeVisible();
});

it('blocks incomplete approval/save with a visible explanation', async () => {
  await mount();
  expect(screen.getByRole('button', { name: 'Approve A' })).toBeDisabled();
  expect(within(row('A')).getByText('Choose both a standard column and a LOB target.')).toBeVisible();
  await userEvent.selectOptions(within(row('A')).getByLabelText('Standard column A', { exact: true }), 'first');
  await userEvent.selectOptions(within(row('A')).getByLabelText('LOB A', { exact: true }), '');
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(screen.getByRole('alert')).toHaveTextContent('Choose a standard column and LOB target for columns A');
  expect(api.saveMappings).not.toHaveBeenCalled();
});

it('stages approval/rejection and resets a reviewed row to Draft when edited', async () => {
  await mount(); await map('A');
  await waitFor(() => expect(screen.getByRole('button', { name: 'Approve A' })).toBeEnabled());
  await userEvent.click(screen.getByRole('button', { name: 'Approve A' }));
  expect(within(row('A')).getByText('Approved', { exact: true })).toBeVisible();
  expect(api.saveMappings).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  await screen.findByText(/Saved mappings\./);
  await userEvent.selectOptions(within(row('A')).getByLabelText('Standard column A', { exact: true }), 'last');
  expect(within(row('A')).getByText('Draft', { exact: true })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Reject A' }));
  expect(within(row('A')).getByText('Rejected', { exact: true })).toBeVisible();
  expect(within(row('A')).getByLabelText('Standard column A', { exact: true })).toHaveValue('last');
});

it('bulk approval reports incomplete selected rows and approves only eligible ones', async () => {
  await mount(); await map('A');
  await userEvent.click(screen.getByLabelText('Select mapping A'));
  expect(screen.getByLabelText('Select mapping B')).toBeDisabled();
  await userEvent.click(screen.getByRole('button', { name: 'Approve selected' }));
  expect(screen.getByText(/1 row\(s\) staged for approval/)).toBeVisible();
  expect(within(row('A')).getByText('Approved', { exact: true })).toBeVisible();
  expect(within(row('B')).getByText('Unmapped', { exact: true })).toBeVisible();
});

it('filters and sorts without discarding unsaved edits', async () => {
  await mount(); await map('C', 'last'); await map('A', 'first');
  await userEvent.type(screen.getByLabelText('Search raw header'), 'Address');
  expect(screen.queryByRole('row', { name: 'Mapping column A' })).not.toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText('Status filter'), 'draft');
  expect(screen.getAllByRole('row')).toHaveLength(2);
  await userEvent.clear(screen.getByLabelText('Search raw header'));
  await userEvent.selectOptions(screen.getByLabelText('Status filter'), 'all');
  await userEvent.selectOptions(screen.getByLabelText('Standard column filter'), 'last');
  expect(screen.getAllByRole('row').slice(1).map(element => element.getAttribute('data-header-id'))).toEqual(['header-2']);
  await userEvent.selectOptions(screen.getByLabelText('Standard column filter'), 'all');
  await userEvent.selectOptions(screen.getByLabelText('LOB target filter'), 'demographics');
  expect(screen.getAllByRole('row')).toHaveLength(3);
  await userEvent.selectOptions(screen.getByLabelText('LOB target filter'), 'all');
  await userEvent.selectOptions(screen.getByLabelText('Mapped state'), 'unmapped');
  expect(screen.getAllByRole('row').slice(1).map(element => element.getAttribute('data-header-id'))).toEqual(['header-1', 'header-3']);
  await userEvent.selectOptions(screen.getByLabelText('Mapped state'), 'all');
  await userEvent.click(screen.getByRole('button', { name: 'Toggle sort direction' }));
  expect(screen.getAllByRole('row').slice(1).map(element => element.getAttribute('data-header-id'))).toEqual(['header-3', 'header-2', 'header-1', 'header-0']);
  await userEvent.selectOptions(screen.getByLabelText('Sort rows'), 'canonical');
  expect(screen.getAllByRole('row').slice(1).map(element => element.getAttribute('data-header-id'))).toEqual(['header-2', 'header-0', 'header-1', 'header-3']);
  expect(within(row('C')).getByLabelText('Standard column C', { exact: true })).toHaveValue('last');
  expect(screen.getByText('2 unsaved row(s)')).toBeVisible();
});

it('shows structural context and current mapping in the details panel', async () => {
  await mount(); await map('A');
  await userEvent.click(screen.getByRole('button', { name: 'Details A' }));
  const detail = screen.getByRole('region', { name: 'Mapping details' });
  for (const value of ['Normalized Header', 'Sample Values', 'Inferred Data Type', 'Left Neighbor', 'Right Neighbor', 'Current Status', 'Tier Used', 'Reasoning']) expect(within(detail).getByText(value)).toBeVisible();
  expect(within(detail).getByText('Synthetic context')).toBeVisible();
  expect(within(detail).getByText('FIRST_NAME')).toBeVisible();
});

it('exports saved state while keeping browser edits unsaved', async () => {
  await mount(); await map('A');
  await userEvent.click(screen.getByRole('button', { name: 'Export CSV' }));
  await userEvent.click(screen.getByRole('button', { name: 'Export JSON' }));
  expect(api.downloadMappings).toHaveBeenCalledWith('file-1', 'sheet-1', 'csv');
  expect(api.downloadMappings).toHaveBeenCalledWith('file-1', 'sheet-1', 'json');
  expect(api.saveMappings).not.toHaveBeenCalled();
  expect(screen.getByText('1 unsaved row(s)')).toBeVisible();
});

function GuardHarness() {
  const { route, onDirtyChange } = useMappingNavigation();
  return <><a href="#canonical">Leave workspace</a>{route.page === 'workspace'
    ? <ManualMapping fileId="file-1" sheetId="sheet-1" onDirtyChange={onDirtyChange} /> : <h1>Canonical page</h1>}</>;
}

it('warns before navigation and reload; cancel preserves edits', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
  render(<GuardHarness />);
  await screen.findByRole('row', { name: 'Mapping column A' }); await map('A');
  const unload = new Event('beforeunload', { cancelable: true });
  window.dispatchEvent(unload);
  expect(unload.defaultPrevented).toBe(true);
  await userEvent.click(screen.getByRole('link', { name: 'Leave workspace' }));
  expect(confirm).toHaveBeenCalledWith('Discard unsaved edits and leave this workspace?');
  expect(row('A')).toBeVisible();
  confirm.mockReturnValue(true);
  await userEvent.click(screen.getByRole('link', { name: 'Leave workspace' }));
  expect(await screen.findByText('Canonical page')).toBeVisible();
});

it('keeps the source raw value unmodified after searches and selection changes', async () => {
  await mount(); await map('A');
  fireEvent.change(screen.getByLabelText('Search raw header'), { target: { value: 'Name' } });
  expect(row('A').textContent).toContain(' Name ');
  expect(data.headers[0].raw_header).toBe(' Name ');
});


it('preserves local edits on a 409 conflict and explicitly reloads the saved state', async () => {
  await mount(); await map('A');
  vi.mocked(api.saveMappings).mockRejectedValue(Object.assign(new Error('This mapping changed elsewhere.'), { status: 409 }));
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(await screen.findByRole('button', { name: 'Reload saved mappings' })).toBeVisible();
  expect(within(row('A')).getByLabelText('Standard column A', { exact: true })).toHaveValue('first');
  expect(screen.getByRole('button', { name: 'Save mappings' })).toBeDisabled();
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
  await userEvent.click(screen.getByRole('button', { name: 'Reload saved mappings' }));
  expect(within(row('A')).getByLabelText('Standard column A', { exact: true })).toHaveValue('first');
  confirm.mockReturnValue(true);
  await userEvent.click(screen.getByRole('button', { name: 'Reload saved mappings' }));
  await screen.findByText('Saved state loaded');
  expect(within(row('A')).getByLabelText('Standard column A', { exact: true })).toHaveValue('');
  confirm.mockRestore();
});
