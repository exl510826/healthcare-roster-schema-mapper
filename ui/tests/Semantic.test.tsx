import { evaluatePolicy } from '../src/policyApi';
import { getLobDefault } from '../src/reasoningApi';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import ManualMapping from '../src/ManualMapping';
import SemanticSettings from '../src/SemanticSettings';
import SemanticCandidates from '../src/SemanticCandidates';
import { getMapping, saveMappings } from '../src/mappingApi';
import type { MappingData } from '../src/mappingApi';
import { retrieveSemantic } from '../src/semanticApi';
import type { SemanticCandidate, SemanticResult } from '../src/semanticApi';
import { catalogueRequest } from '../src/catalogueApi';

vi.mock('../src/reasoningApi', () => ({ getLobDefault: vi.fn(), reasonHeader: vi.fn() }));
vi.mock('../src/policyApi', async importOriginal => ({ ...await importOriginal<typeof import('../src/policyApi')>(), evaluatePolicy: vi.fn() }));
vi.mock('../src/mappingApi', () => ({ getMapping: vi.fn(), saveMappings: vi.fn(), downloadMappings: vi.fn() }));
vi.mock('../src/semanticApi', async importOriginal => ({ ...await importOriginal<typeof import('../src/semanticApi')>(), retrieveSemantic: vi.fn() }));
vi.mock('../src/catalogueApi', () => ({ catalogueRequest: vi.fn() }));
const column = (id: string) => ({ canonical_id: id, canonical_name: id.toUpperCase(), description: 'Definition', domain: 'Member', data_type: 'string', active: true, is_synthetic: true, default_lob_target_id: 'lob', created_at: '', updated_at: '' });
const data: MappingData = { headers: ['unresolved', 'memory', 'conflict'].map((name, i) => ({ source_header_id: `h${i}`, source_sheet_id: 'sheet', column_index: i, column_letter: 'ABC'[i], raw_header: name, normalized_header: name, inferred_data_type: 'string', sample_values: [], neighbor_headers: { left: null, right: null } })), decisions: [], canonical_columns: [column('first'), column('other')], lob_targets: [{ lob_target_id: 'lob', lob_target_name: 'Demographics', lob: 'Demographics', entity: null, state: null, active: true, is_synthetic: true, created_at: '', updated_at: '' }] };
const candidate = (id: string, rank: number): SemanticCandidate => ({ canonical_id: id, canonical_name: id.toUpperCase(), rank, similarity_score: rank === 1 ? .8 : .7, description: 'Definition', business_definition: 'Business meaning', domain: 'Member', data_type: 'string', aliases: [], abbreviations: [], negative_keywords: ['provider'], valid_lob_target_ids: [] });
const result: SemanticResult = { rows: [{ source_header_id: 'h0', retrieval_status: 'semantic_retrieved', semantic_index_version_id: 'index', candidates: [candidate('first', 1), candidate('other', 2)], message: null }, { source_header_id: 'h1', retrieval_status: 'memory_resolved', candidates: [], semantic_index_version_id: null, message: null }, { source_header_id: 'h2', retrieval_status: 'memory_conflict', candidates: [], semantic_index_version_id: null, message: null }] };
const row = (letter: string) => within(screen.getByRole('row', { name: `Mapping column ${letter}` }));
async function mount() { render(<ManualMapping fileId="file" sheetId="sheet" />); await screen.findByText('Saved state loaded'); }
async function retrieve() { await userEvent.click(screen.getByRole('button', { name: 'Retrieve semantic candidates' })); await screen.findByRole('button', { name: /OTHER.*Rank 2/ }); }
beforeEach(() => {
  vi.mocked(evaluatePolicy).mockImplementation(async (_file, _sheet, decisions) => decisions.map(item => ({ source_header_id: item.source_header_id, policy_version_id: 'test-policy', policy_outcome: 'eligible', calibrated_confidence: 1, raw_confidence: null, confidence_reason: 'Synthetic calibrated policy fixture', guardrails: [] })));
  vi.mocked(getLobDefault).mockResolvedValue({ default_lob_target_id: 'lob', allowed_lob_target_ids: ['lob'], lob_default_warning: null });
  vi.clearAllMocks(); vi.mocked(getMapping).mockResolvedValue(structuredClone(data)); vi.mocked(saveMappings).mockResolvedValue(structuredClone(data)); vi.mocked(retrieveSemantic).mockResolvedValue(structuredClone(result));
  vi.mocked(catalogueRequest).mockResolvedValue({ status: 'ready', index_status: 'ready', model_available: true, catalogue_version_number: 19, embedding_model_name: 'qwen3-embedding:0.6b', embedding_model_revision: 'revision', embedding_dimension: 1024, top_k: 5, index: { semantic_index_version_id: 'index', catalogue_version_number: 19 } });
});

it('places Top-K immediately after Standard Column and preserves candidate ranking', async () => {
  await mount(); await retrieve();
  expect(screen.getAllByRole('columnheader').map(element => element.textContent)).toEqual(['Select', 'Raw Col', 'Standard Column', 'Top-K Candidates', 'LOB Target', 'Tier Used', 'Reasoning', 'Status']);
  const chips = row('A').getAllByRole('button').filter(element => element.classList.contains('candidate-chip'));
  expect(chips.map(element => element.textContent)).toEqual(['FIRSTRank 1 · Similarity 0.800', 'OTHERRank 2 · Similarity 0.700']);
  expect(row('B').getByLabelText('No semantic candidates')).toHaveTextContent('—');
  expect(row('C').getByLabelText('No semantic candidates')).toHaveTextContent('—');
  expect(saveMappings).not.toHaveBeenCalled();
});

it('candidate #2 selects canonical, marks dirty and selected, and auto-populates the editable default LOB', async () => {
  await mount(); await retrieve();
  const chip = row('A').getByRole('button', { name: /OTHER.*Rank 2/ });
  await userEvent.click(chip);
  expect(chip).toHaveAttribute('aria-pressed', 'true'); expect(chip).toHaveTextContent('✓');
  expect(row('A').getByLabelText('Standard column A', { exact: true })).toHaveValue('other');
  expect(row('A').getByLabelText('LOB A', { exact: true })).toHaveValue('lob');
  expect(screen.getByText('1 unsaved row(s)')).toBeVisible();
  expect(row('A').getByText('Draft', { exact: true })).toBeVisible(); expect(saveMappings).not.toHaveBeenCalled();
  await userEvent.selectOptions(row('A').getByLabelText('LOB A', { exact: true }), 'lob');
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(saveMappings).toHaveBeenCalledWith('file', 'sheet', [expect.objectContaining({ source_header_id: 'h0', standardized_col_id: 'other', lob_target_id: 'lob', status: 'draft', revision_number: 0, accept_semantic: true, lob_target_override: true })]);
});

it('NO_VALID_MAPPING is separate, human-selected and drops semantic provenance', async () => {
  await mount(); await retrieve(); await userEvent.click(row('A').getByRole('button', { name: 'NO_VALID_MAPPING' }));
  expect(row('A').getByText('No Mapping', { exact: true })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  const { policy_version_id: _policy, ...decision } = vi.mocked(saveMappings).mock.calls[0][2][0];
  expect(decision).toEqual({ source_header_id: 'h0', standardized_col_id: null, lob_target_id: null, status: 'no_mapping', revision_number: 0 });
});

it('manual override clears selected chip and semantic selection intent', async () => {
  await mount(); await retrieve(); await userEvent.click(row('A').getByRole('button', { name: /OTHER.*Rank 2/ }));
  await userEvent.selectOptions(row('A').getByLabelText('Standard column A', { exact: true }), 'first');
  expect(row('A').getByRole('button', { name: /OTHER.*Rank 2/ })).toHaveAttribute('aria-pressed', 'false');
  await userEvent.selectOptions(row('A').getByLabelText('LOB A', { exact: true }), 'lob'); await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(vi.mocked(saveMappings).mock.calls[0][2][0]).not.toHaveProperty('accept_semantic');
});

it('loading or retrieval failure keeps manual selections available', async () => {
  vi.mocked(retrieveSemantic).mockRejectedValueOnce(new Error('Semantic retrieval unavailable.'));
  await mount(); await userEvent.click(screen.getByRole('button', { name: 'Retrieve semantic candidates' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Semantic retrieval unavailable.');
  expect(row('A').getByLabelText('Standard column A', { exact: true })).toBeEnabled();
  vi.mocked(retrieveSemantic).mockImplementationOnce(() => new Promise(() => {}));
  await userEvent.click(screen.getByRole('button', { name: 'Retrieve semantic candidates' }));
  expect(screen.getByText('Retrieving local semantic candidates…')).toBeVisible();
  expect(row('A').getByLabelText('Standard column A', { exact: true })).toBeEnabled();
});

it.each([['ready', 'Ready'], ['stale', 'Stale'], ['building', 'Building'], ['failed', 'Failed'], ['model_unavailable', 'Model Unavailable']])('Settings displays %s', async (status, visible) => {
  vi.mocked(catalogueRequest).mockResolvedValue({ status, index_status: status, embedding_model_name: 'qwen3-embedding:0.6b', embedding_dimension: 1024, catalogue_version_number: 19, top_k: 5, index: null });
  render(<SemanticSettings />); expect(await screen.findByText(visible, { exact: true })).toBeVisible();
});

it('Settings rebuild and refresh are explicit actions', async () => {
  render(<SemanticSettings />); await screen.findByText('Ready', { exact: true });
  await userEvent.click(screen.getByRole('button', { name: 'Rebuild Index' }));
  await waitFor(() => expect(catalogueRequest).toHaveBeenCalledWith('semantic/rebuild', { method: 'POST' }));
  expect(await screen.findByText('Ready', { exact: true })).toBeVisible();
});

it('shows hybrid ranks and independent cosine scores without changing AI stars', () => {
  const hybrid = { ...candidate('npi', 1), similarity_score: .54, retrieval_method: 'bm25-cosine-rrf-v1',
    retrieval_window: 10, rrf_constant: 60, rrf_score: 1 / 61, cosine_rank: 11,
    bm25_rank: 1, bm25_score: 2.4, cosine_contributed: false, bm25_contributed: true };
  render(<SemanticCandidates result={{...result.rows[0], candidates: [hybrid]}} selectedId={null}
    select={vi.fn()} noMapping={vi.fn()} disabled={false} />);
  const chip = screen.getByRole('button', {name: /NPI.*Hybrid rank 1/});
  expect(chip).toHaveTextContent('Cosine 0.540');
  expect(chip).toHaveTextContent('BM25 #1 · Cosine #11 · RRF 0.0164');
  expect(chip).toHaveAttribute('title', expect.stringContaining('not mapping confidence'));
});
