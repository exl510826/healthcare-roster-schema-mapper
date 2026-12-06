import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import ManualMapping from '../src/ManualMapping';
import PolicyDetails from '../src/PolicyDetails';
import PolicySettings from '../src/PolicySettings';
import { getMapping, saveMappings } from '../src/mappingApi';
import type { MappingData } from '../src/mappingApi';
import { evaluatePolicy } from '../src/policyApi';
import type { Governance } from '../src/policyApi';
import { getLobDefault } from '../src/reasoningApi';

vi.mock('../src/policyApi', async original => ({ ...await original<typeof import('../src/policyApi')>(), evaluatePolicy: vi.fn() }));
vi.mock('../src/mappingApi', () => ({ getMapping: vi.fn(), saveMappings: vi.fn(), downloadMappings: vi.fn() }));
vi.mock('../src/reasoningApi', () => ({ getLobDefault: vi.fn(), reasonHeader: vi.fn() }));
const data: MappingData = { headers: [{ source_header_id: 'h', source_sheet_id: 's', column_index: 0, column_letter: 'A', raw_header: 'Synthetic header', normalized_header: 'synthetic header', inferred_data_type: 'string', sample_values: [], neighbor_headers: { left: null, right: null } }], decisions: [], canonical_columns: [{ canonical_id: 'member', canonical_name: 'MEMBER', description: 'Synthetic', domain: 'Test', data_type: 'string', active: true, is_synthetic: true, default_lob_target_id: 'demo', created_at: '', updated_at: '' }], lob_targets: [{ lob_target_id: 'demo', lob_target_name: 'Demo', lob: 'Demo', entity: null, state: null, active: true, is_synthetic: true, created_at: '', updated_at: '' }] };
const governance = (outcome: Governance['policy_outcome']): Governance => ({ source_header_id: 'h', policy_version_id: 'POLICY_A', policy_outcome: outcome, calibrated_confidence: outcome === 'eligible' ? .98 : null, raw_confidence: .99, confidence_reason: 'No trustworthy calibration; individual review required.', guardrails: [{ rule_id: outcome === 'blocked' ? 'datatype_compatibility' : 'duplicate_canonical', rule_version: '1', overrideable: outcome === 'needs_review', result: outcome === 'blocked' ? 'block' : outcome === 'needs_review' ? 'review' : 'pass', reason_summary: outcome === 'blocked' ? 'Boolean cannot map to date.' : 'Review duplicate canonical target.' }] });
beforeEach(() => {
  vi.mocked(getMapping).mockResolvedValue(structuredClone(data));
  vi.mocked(getLobDefault).mockResolvedValue({ default_lob_target_id: 'demo', allowed_lob_target_ids: ['demo'], lob_default_warning: null });
});

it.each(['eligible', 'needs_review', 'blocked'] as const)('renders and filters %s, permits bulk selection only when eligible', async outcome => {
  vi.mocked(evaluatePolicy).mockResolvedValue([governance(outcome)]);
  render(<ManualMapping fileId="f" sheetId="s" />); await screen.findByText('Saved state loaded');
  await userEvent.selectOptions(screen.getByLabelText('Standard column A', { exact: true }), 'member');
  const row = within(screen.getByRole('row', { name: 'Mapping column A' }));
  const label = outcome === 'eligible' ? 'Eligible' : outcome === 'needs_review' ? 'Needs Review' : 'Blocked';
  await waitFor(() => expect(row.getByText(label, { exact: true })).toBeVisible());
  expect(row.getByRole('button', { name: 'Approve A' })).toHaveProperty('disabled', outcome === 'blocked');
  expect(row.getByLabelText('Select mapping A')).toHaveProperty('disabled', outcome !== 'eligible');
  await userEvent.selectOptions(screen.getByLabelText('Status filter'), outcome); expect(screen.getByRole('row', { name: 'Mapping column A' })).toBeVisible();
  await userEvent.click(row.getByRole('button', { name: 'Details A' })); expect(screen.getByRole('region', { name: 'Policy details' })).toHaveTextContent('POLICY_A'); expect(screen.getByText('0.990 (uncalibrated)')).toBeVisible();
  expect(saveMappings).not.toHaveBeenCalled();
});

it('requires a reason for supported overrides and never offers hard-rule bypass', async () => {
  const override = vi.fn(); const rendered = render(<PolicyDetails governance={governance('needs_review')} override={override} />);
  await userEvent.selectOptions(screen.getByLabelText('Override rule'), 'duplicate_canonical'); expect(screen.getByRole('button', { name: 'Apply rule override' })).toBeDisabled();
  await userEvent.type(screen.getByLabelText('Override reason'), 'Reviewed legitimate duplicate'); await userEvent.click(screen.getByRole('button', { name: 'Apply rule override' })); expect(override).toHaveBeenCalledWith({ rule_id: 'duplicate_canonical', reason: 'Reviewed legitimate duplicate' });
  rendered.rerender(<PolicyDetails governance={governance('blocked')} override={override} />); expect(screen.queryByLabelText('Override rule')).not.toBeInTheDocument();
});

it('shows active policy settings, unavailable calibration, and the 1% target', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ policy_version_id: 'POLICY_A', datatype_matrix_version: 'datatype-v1', negative_keyword_policy_version: 'negative-v1', confidence_calibration_version: null, eligible_confidence_threshold: null, maximum_false_mapping_rate: .01, calibration_status: 'insufficient_labelled_data' }))));
  render(<PolicySettings />); await screen.findByText('POLICY_A'); expect(screen.getByText('1.0%')).toBeVisible(); expect(screen.getByText('Not established by validation')).toBeVisible(); expect(screen.getByText('insufficient labelled data')).toBeVisible();
});
