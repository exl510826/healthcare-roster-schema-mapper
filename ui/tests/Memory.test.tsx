import { evaluatePolicy } from '../src/policyApi';
import { getLobDefault } from '../src/reasoningApi';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import ManualMapping from '../src/ManualMapping';
import MemoryRegistry from '../src/MemoryRegistry';
import { getMapping, saveMappings } from '../src/mappingApi';
import type { MappingData } from '../src/mappingApi';
import { resolveMemory } from '../src/memoryApi';
import type { MemoryResult, RegistryEntry } from '../src/memoryApi';
import { catalogueRequest } from '../src/catalogueApi';

vi.mock('../src/reasoningApi', () => ({ getLobDefault: vi.fn(), reasonHeader: vi.fn() }));
vi.mock('../src/policyApi', async importOriginal => ({ ...await importOriginal<typeof import('../src/policyApi')>(), evaluatePolicy: vi.fn() }));
vi.mock('../src/mappingApi', () => ({ getMapping: vi.fn(), saveMappings: vi.fn(), downloadMappings: vi.fn() }));
vi.mock('../src/catalogueApi', () => ({ catalogueRequest: vi.fn() }));
vi.mock('../src/memoryApi', async importOriginal => ({ ...await importOriginal<typeof import('../src/memoryApi')>(), resolveMemory: vi.fn() }));

const column = (id: string) => ({ canonical_id: id, canonical_name: id.toUpperCase(), description: 'Synthetic definition', domain: 'Demographics', data_type: 'string', active: true, is_synthetic: true, default_lob_target_id: 'lob', created_at: '', updated_at: '' });
const data: MappingData = {
  headers: ['dob', 'duplicate', 'duplicate'].map((name, index) => ({ source_header_id: `h${index}`, source_sheet_id: 'sheet', column_index: index, column_letter: 'ABC'[index], raw_header: name, normalized_header: name, inferred_data_type: 'string', sample_values: [], neighbor_headers: { left: null, right: null } })),
  decisions: [], canonical_columns: [column('first'), column('other')], lob_targets: [{ lob_target_id: 'lob', lob_target_name: 'Demographics', lob: 'Demographics', entity: null, state: null, active: true, is_synthetic: true, created_at: '', updated_at: '' }],
};
const result = (): MemoryResult => ({ context: { filename_parse_status: 'parsed', lob: 'MEDICAID', state: 'TX', roster_id: 'R1', provider_name: 'Example' }, summary: { tier_0: 0, tier_1: 1, tier_2: 0, tier_3: 0, conflicts: 0, unresolved: 2 }, suggestions: [{ source_header_id: 'h0', resolution: 'matched', tier: 'tier_1', decision_kind: 'mapping', standardized_col_id: 'first', lob_target_id: 'lob', reasoning_summary: 'Approved within this roster context.', evidence: { support_count: 2 } }, ...['h1', 'h2'].map(source_header_id => ({ source_header_id, resolution: 'skipped' as const, tier: null, reasoning_summary: 'Duplicate header requires manual review.' }))] });
const row = (letter: string) => within(screen.getByRole('row', { name: `Mapping column ${letter}` }));
async function mount() { render(<ManualMapping fileId="file" sheetId="sheet" />); await screen.findByText('Saved state loaded'); }
async function apply() { await userEvent.click(screen.getByRole('button', { name: 'Resolve memory' })); await screen.findByText('Tier 1: 1'); await userEvent.click(screen.getByRole('button', { name: 'Apply Memory Suggestions' })); }
let entries: RegistryEntry[];
beforeEach(() => {
  vi.mocked(evaluatePolicy).mockImplementation(async (_file, _sheet, decisions) => decisions.map(item => ({ source_header_id: item.source_header_id, policy_version_id: 'test-policy', policy_outcome: 'needs_review', calibrated_confidence: null, raw_confidence: null, confidence_reason: 'No calibration', guardrails: [] })));
  vi.mocked(getLobDefault).mockResolvedValue({ default_lob_target_id: 'lob', allowed_lob_target_ids: ['lob'], lob_default_warning: null });
  vi.clearAllMocks();
  vi.mocked(getMapping).mockResolvedValue(structuredClone(data));
  vi.mocked(saveMappings).mockResolvedValue(structuredClone(data));
  vi.mocked(resolveMemory).mockResolvedValue(result());
  entries = [{ tier3_staging_id: 'stage', normalized_header: 'dob', canonical_id: 'first', lob_target_id: 'lob', decision_kind: 'mapping', lob: null, state: null, provider_name: null, discovered_by: 'manual', reasoning_summary: 'Human evidence', review_status: 'pending', created_at: '2026-10-16T12:00:00' }];
  vi.mocked(catalogueRequest).mockImplementation(async (path, options) => {
    if (options?.method === 'POST') return {};
    if (!path.startsWith('tier3/staging?')) return { items: entries, total: entries.length };
    const reviewStatus = new URLSearchParams(path.split('?')[1]).get('review_status');
    const items = entries.filter(item => !reviewStatus || item.review_status === reviewStatus);
    const status_counts = Object.fromEntries(['pending', 'approved', 'rejected'].map(status => [status, entries.filter(item => item.review_status === status).length]));
    return { items, total: items.length, status_counts };
  });
  vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(url.includes('canonical') ? data.canonical_columns : data.lob_targets))));
});

it('resolves without saving, applies only matches as drafts, and sends only memory intent', async () => {
  await mount(); await apply();
  expect(row('A').getByLabelText('Standard column A', { exact: true })).toHaveValue('first');
  expect(row('A').getByText('Tier 1', { exact: true })).toBeVisible();
  expect(row('A').getByText('Draft', { exact: true })).toBeVisible();
  expect(row('B').getByText('Unmapped', { exact: true })).toBeVisible();
  expect(screen.getByText('Unresolved: 2')).toBeVisible();
  expect(saveMappings).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(saveMappings).toHaveBeenCalledWith('file', 'sheet', [expect.objectContaining({ source_header_id: 'h0', standardized_col_id: 'first', lob_target_id: 'lob', status: 'draft', revision_number: 0, accept_memory: true })]);
});

it('manual override drops memory intent and changes tier to manual', async () => {
  await mount(); await apply();
  await userEvent.selectOptions(row('A').getByLabelText('Standard column A', { exact: true }), 'other');
  expect(row('A').getByText('Manual', { exact: true })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(vi.mocked(saveMappings).mock.calls[0][2][0]).not.toHaveProperty('accept_memory');
});

it('negative suggestions require explicit review and save as drafts first', async () => {
  const negative = result(); negative.suggestions[0] = { ...negative.suggestions[0], decision_kind: 'no_mapping', standardized_col_id: null, lob_target_id: null };
  vi.mocked(resolveMemory).mockResolvedValue(negative);
  await mount(); await apply();
  expect(row('A').getByText('Draft', { exact: true })).toBeVisible();
  expect(row('A').getByLabelText('Standard column A', { exact: true })).toHaveValue('NO_VALID_MAPPING');
  expect(saveMappings).not.toHaveBeenCalled();
  await waitFor(() => expect(row('A').getByRole('button', { name: 'Approve A' })).toBeEnabled());
  await userEvent.click(row('A').getByRole('button', { name: 'Approve A' }));
  expect(row('A').getByText('No Mapping', { exact: true })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(vi.mocked(saveMappings).mock.calls[0][2][0]).toMatchObject({ status: 'no_mapping', standardized_col_id: null, accept_memory: true });
});

it('conflict shows outcomes and leaves the mapping unresolved', async () => {
  const conflict = result(); conflict.summary = { conflicts: 1, unresolved: 2 };
  conflict.suggestions[0] = { source_header_id: 'h0', resolution: 'conflict', tier: 'tier_0', evidence: { support_count: 3 }, outcomes: [{ decision_kind: 'mapping', canonical_id: 'first', lob_target_id: 'lob' }, { decision_kind: 'mapping', canonical_id: 'other', lob_target_id: 'lob' }] };
  vi.mocked(resolveMemory).mockResolvedValue(conflict);
  await mount(); await userEvent.click(screen.getByRole('button', { name: 'Resolve memory' }));
  expect(await screen.findByText(/Memory conflict — manual review required/)).toHaveTextContent('FIRST / OTHER');
  expect(screen.getByRole('button', { name: 'Apply Memory Suggestions' })).toBeDisabled();
  expect(row('A').getByText('Unmapped', { exact: true })).toBeVisible();
});

it('memory loading and errors preserve manual mapping availability', async () => {
  vi.mocked(resolveMemory).mockImplementationOnce(() => new Promise(() => {}));
  await mount(); await userEvent.click(screen.getByRole('button', { name: 'Resolve memory' }));
  expect(screen.getByText('Resolving deterministic memory…')).toBeVisible();
  expect(row('A').getByLabelText('Standard column A', { exact: true })).toBeEnabled();
});

it('memory resolver errors are visible and retryable', async () => {
  vi.mocked(resolveMemory).mockRejectedValueOnce(new Error('Memory unavailable'));
  await mount(); await userEvent.click(screen.getByRole('button', { name: 'Resolve memory' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Memory unavailable');
  await userEvent.click(screen.getByRole('button', { name: 'Resolve memory' }));
  expect(await screen.findByText('Tier 1: 1')).toBeVisible();
});

it.each(['Approve entry', 'Reject entry'])('Tier 3 %s sends the review action', async action => {
  render(<MemoryRegistry />);
  const button = await screen.findByRole('button', { name: action });
  expect(screen.getByText('Human evidence')).toBeVisible();
  await userEvent.click(button);
  await waitFor(() => expect(catalogueRequest).toHaveBeenCalledWith(`tier3/staging/stage/${action.startsWith('Approve') ? 'approve' : 'reject'}`, { method: 'POST' }));
  expect(await screen.findByText('Review action saved with its audit event.')).toBeVisible();
});

it('uses the metric cards as the only staging filters', async () => {
  render(<MemoryRegistry />);
  await screen.findByText('Human evidence');
  const quickFilters = within(screen.getByRole('group', { name: 'Staging review filters' }));
  const download = screen.getByRole('link', { name: 'Download all staging rows (CSV)' });
  expect(download).toHaveAttribute('download', 'tier3-staging.csv');
  expect(quickFilters.getByRole('button', { name: 'Pending' })).toHaveAccessibleDescription('1');
  await userEvent.click(quickFilters.getByRole('button', { name: 'Rejected' }));
  expect(download).toHaveAttribute('href', '/api/tier3/staging/export');
  expect(quickFilters.getByRole('button', { name: 'Rejected' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.queryByLabelText('Staging review status')).not.toBeInTheDocument();
  expect(screen.queryByRole('searchbox')).not.toBeInTheDocument();
  expect(await screen.findByText('No memory entries match these filters.')).toBeVisible();
  await userEvent.click(quickFilters.getByRole('button', { name: 'Pending' }));
  expect(quickFilters.getByRole('button', { name: 'Pending' })).toHaveAttribute('aria-pressed', 'true');
  expect(await screen.findByText('Human evidence')).toBeVisible();
});

it('registry lists active entries and offers deactivation', async () => {
  entries = [{ ...entries[0], tier3_mapping_id: 'registry', tier3_staging_id: undefined, review_status: undefined, active: true }];
  render(<MemoryRegistry />);
  await userEvent.click(screen.getByRole('button', { name: 'Production registry' }));
  expect(await screen.findByText('active', { exact: true })).toBeVisible();
  expect(screen.queryByRole('link', { name: 'Download all staging rows (CSV)' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Approve entry' })).not.toBeInTheDocument();
  expect(screen.queryByRole('group', { name: 'Staging review filters' })).not.toBeInTheDocument();
  expect(screen.queryByRole('searchbox')).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Deactivate entry' }));
  await waitFor(() => expect(catalogueRequest).toHaveBeenCalledWith('tier3/registry/registry/deactivate', { method: 'POST' }));
});

it('registry errors show retry and empty states', async () => {
  vi.mocked(catalogueRequest).mockRejectedValueOnce(new Error('Registry unavailable'));
  render(<MemoryRegistry />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Registry unavailable');
  entries = [];
  await userEvent.click(screen.getByRole('button', { name: 'Retry memory list' }));
  expect(await screen.findByText('No memory entries match these filters.')).toBeVisible();
});
