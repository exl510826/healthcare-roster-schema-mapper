import { evaluatePolicy } from '../src/policyApi';
import { render, screen, within, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import ManualMapping from '../src/ManualMapping';
import { getMapping, saveMappings } from '../src/mappingApi';
import type { MappingData } from '../src/mappingApi';
import { retrieveSemantic } from '../src/semanticApi';
import type { SemanticCandidate } from '../src/semanticApi';
import { getLobDefault, reasonHeader } from '../src/reasoningApi';
import type { Recommendation } from '../src/reasoningApi';

vi.mock('../src/policyApi', async importOriginal => ({ ...await importOriginal<typeof import('../src/policyApi')>(), evaluatePolicy: vi.fn() }));
vi.mock('../src/mappingApi', () => ({ getMapping: vi.fn(), saveMappings: vi.fn(), downloadMappings: vi.fn() }));
vi.mock('../src/semanticApi', () => ({ retrieveSemantic: vi.fn() }));
vi.mock('../src/reasoningApi', () => ({ getLobDefault: vi.fn(), reasonHeader: vi.fn() }));
const column = (id: string) => ({ canonical_id: id, canonical_name: id.toUpperCase(), description: 'Synthetic definition', domain: 'Member', data_type: 'string', active: true, is_synthetic: true, created_at: '', updated_at: '', default_lob_target_id: id === 'b' ? 'other-lob' : 'lob' });
const data: MappingData = { headers: [{ source_header_id: 'header', source_sheet_id: 'sheet', column_index: 0, column_letter: 'A', raw_header: 'Synthetic field', normalized_header: 'synthetic field', inferred_data_type: 'string', sample_values: ['PRIVATE_SAMPLE'], neighbor_headers: { left: null, right: null } }], decisions: [], canonical_columns: [column('a'), column('b')], lob_targets: ['lob', 'other-lob'].map(id => ({ lob_target_id: id, lob_target_name: id, lob: 'Demographics', entity: null, state: null, active: true, is_synthetic: true, created_at: '', updated_at: '' })) };
const candidates: SemanticCandidate[] = ['a', 'b'].map((id, i) => ({ ...column(id), business_definition: 'Synthetic meaning', rank: i + 1, similarity_score: .8 - i / 10, aliases: [], abbreviations: [], negative_keywords: [], valid_lob_target_ids: [] }));
const semantic = { source_header_id: 'header', retrieval_status: 'semantic_retrieved' as const, semantic_index_version_id: 'index', candidates, message: null };
const recommendation = (source: 'jev' | 'qwen' = 'jev', decision: Recommendation['decision'] = 'map'): Recommendation => ({ ...semantic, recommendation_source: source, decision, canonical_id: decision === 'map' ? 'a' : null, reasoning_summary: 'Concise recommendation evidence.', default_lob_target_id: decision === 'map' ? 'lob' : null, recommendation_token: 'signed-evidence', jev: { status: 'ok', probability: .95 }, ...(source === 'qwen' ? { qwen: { confidence: .91 } } : {}) });
const row = () => within(screen.getByRole('row', { name: 'Mapping column A' }));
beforeEach(() => {
  vi.mocked(evaluatePolicy).mockImplementation(async (_file, _sheet, decisions) => decisions.map(item => ({ source_header_id: item.source_header_id, policy_version_id: 'test-policy', policy_outcome: 'eligible', calibrated_confidence: 1, raw_confidence: null, confidence_reason: 'Synthetic calibrated policy fixture', guardrails: [] })));
   vi.mocked(getMapping).mockResolvedValue(structuredClone(data)); vi.mocked(saveMappings).mockResolvedValue(structuredClone(data));
  vi.mocked(retrieveSemantic).mockResolvedValue({ rows: [semantic] }); vi.mocked(reasonHeader).mockResolvedValue(recommendation());
  vi.mocked(getLobDefault).mockImplementation(async id => ({ default_lob_target_id: id === 'b' ? 'other-lob' : 'lob', allowed_lob_target_ids: ['lob', 'other-lob'], lob_default_warning: null }));
});
async function mount() { render(<ManualMapping fileId="file" sheetId="sheet" />); await screen.findByText('Saved state loaded'); await userEvent.click(screen.getByRole('button', { name: 'Retrieve semantic candidates' })); await screen.findByRole('button', { name: 'Get AI recommendation' }); }
async function reason() { await userEvent.click(screen.getByRole('button', { name: 'Get AI recommendation' })); await screen.findByText('Concise recommendation evidence.'); }

it.each(['jev', 'qwen'] as const)('%s recommendation highlights a candidate without changing or saving the mapping', async source => {
  vi.mocked(reasonHeader).mockResolvedValue(recommendation(source)); await mount(); await reason();
  expect(row().getByRole('button', { name: new RegExp(`${source === 'jev' ? 'JEV' : 'QWEN'}.*A.*Rank 1`) })).toHaveTextContent('★');
  expect(row().getByLabelText('Standard column A', { exact: true })).toHaveValue(''); expect(saveMappings).not.toHaveBeenCalled();
  expect(row().getByText('Unmapped', { exact: true })).toBeVisible();
  await userEvent.click(row().getByRole('button', { name: `Accept ${source === 'jev' ? 'JEV' : 'Qwen'} recommendation` }));
  expect(row().getByLabelText('Standard column A', { exact: true })).toHaveValue('a'); expect(row().getByLabelText('LOB A', { exact: true })).toHaveValue('lob');
  expect(row().getByLabelText('LOB A', { exact: true })).toBeEnabled(); expect(row().getByText('Draft', { exact: true })).toBeVisible();
  expect(screen.getByText('1 unsaved row(s)')).toBeVisible(); expect(saveMappings).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(vi.mocked(saveMappings).mock.calls[0][2][0]).toMatchObject({ accept_ai: true, recommendation_token: 'signed-evidence', lob_target_id: 'lob', standardized_col_id: 'a' });
});

it('manual canonical override refreshes default LOB and carries original signed recommendation', async () => {
  await mount(); await reason(); await userEvent.click(row().getByRole('button', { name: 'Accept JEV recommendation' }));
  await userEvent.selectOptions(row().getByLabelText('Standard column A', { exact: true }), 'b');
  expect(row().getByLabelText('LOB A', { exact: true })).toHaveValue('other-lob'); expect(row().getByText('Manual', { exact: true })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  const value = vi.mocked(saveMappings).mock.calls[0][2][0]; expect(value).not.toHaveProperty('accept_ai'); expect(value.recommendation_token).toBe('signed-evidence');
});

it('human LOB override stays editable, explicit, and manual', async () => {
  await mount(); await reason(); await userEvent.click(row().getByRole('button', { name: 'Accept JEV recommendation' }));
  await userEvent.selectOptions(row().getByLabelText('LOB A', { exact: true }), 'other-lob');
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(vi.mocked(saveMappings).mock.calls[0][2][0]).toMatchObject({ lob_target_override: true, lob_target_id: 'other-lob', recommendation_token: 'signed-evidence' });
});

it('negative recommendation is separate and requires explicit human confirmation', async () => {
  vi.mocked(reasonHeader).mockResolvedValue(recommendation('jev', 'no_valid_mapping')); await mount(); await reason();
  expect(row().getByRole('button', { name: '★ NO_VALID_MAPPING' })).toBeVisible();
  expect(saveMappings).not.toHaveBeenCalled(); await userEvent.click(row().getByRole('button', { name: 'Accept JEV recommendation' }));
  expect(row().getByLabelText('LOB A', { exact: true })).toHaveValue(''); expect(row().getByText('Draft', { exact: true })).toBeVisible();
  await waitFor(() => expect(row().getByRole('button', { name: 'Approve A' })).toBeEnabled());
  await userEvent.click(row().getByRole('button', { name: 'Approve A' })); expect(row().getByText('No Mapping', { exact: true })).toBeVisible();
});

it('needs-review result keeps all candidates available without preselection', async () => {
  vi.mocked(reasonHeader).mockResolvedValue({ ...recommendation('qwen', 'needs_review'), recommendation_source: 'needs_review' }); await mount(); await reason();
  expect(row().getByText('AI: Needs Review', { exact: true })).toBeVisible(); expect(row().queryByRole('button', { name: /Accept .* recommendation/ })).toBeNull();
  expect(row().getByLabelText('Standard column A', { exact: true })).toHaveValue(''); await userEvent.click(row().getByRole('button', { name: /B.*Rank 2/ }));
  expect(row().getByLabelText('LOB A', { exact: true })).toHaveValue('other-lob');
});

it('AI transport failure leaves manual Top-K selection working', async () => {
  vi.mocked(reasonHeader).mockRejectedValue(new Error('AI unavailable')); await mount(); await userEvent.click(screen.getByRole('button', { name: 'Get AI recommendation' }));
  expect(await screen.findByText('AI unavailable')).toBeVisible(); await userEvent.click(row().getByRole('button', { name: /B.*Rank 2/ }));
  expect(row().getByLabelText('Standard column A', { exact: true })).toHaveValue('b'); expect(row().getByLabelText('LOB A', { exact: true })).toHaveValue('other-lob');
});

it('missing default warns clearly and still permits an explicit allowed human LOB choice', async () => {
  vi.mocked(getMapping).mockResolvedValue({ ...structuredClone(data), canonical_columns: data.canonical_columns.map(column => ({ ...column, default_lob_target_id: null })) });
  vi.mocked(getLobDefault).mockResolvedValue({ default_lob_target_id: null, allowed_lob_target_ids: ['lob'], lob_default_warning: 'Configure a default or choose an allowed LOB target manually.' });
  await mount(); await userEvent.selectOptions(row().getByLabelText('Standard column A', { exact: true }), 'a');
  expect(await screen.findByText('Configure a default or choose an allowed LOB target manually.')).toBeVisible();
  expect(row().getByLabelText('LOB A', { exact: true })).toHaveValue('');
  await userEvent.selectOptions(row().getByLabelText('LOB A', { exact: true }), 'lob');
  await userEvent.click(screen.getByRole('button', { name: 'Save mappings' }));
  expect(vi.mocked(saveMappings).mock.calls[0][2][0]).toMatchObject({ lob_target_override: true, lob_target_id: 'lob' });
});
