import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import BulkMappingReview, { RunMetrics } from '../src/BulkMappingReview';
import * as workflow from '../src/sheetWorkflowApi';
import { getMapping } from '../src/mappingApi';
import type { MappingData } from '../src/mappingApi';
import type { SheetCard, SheetRun } from '../src/sheetWorkflowApi';

vi.mock('../src/mappingApi', () => ({ getMapping: vi.fn() }));
vi.mock('../src/sheetWorkflowApi', () => ({ getSheetCard: vi.fn(), getSheetRun: vi.fn(), ensureSheetRun: vi.fn(), workflowRequest: vi.fn(), downloadUrl: (p: string) => '/api/' + p }));
const card = { source_file_id: 'file-1', source_sheet_id: 'sheet-1', parent_filename: 'roster.csv', display_filename: 'roster.csv', sheet_name: 'CSV', revision: 1, mapping_enabled: true, header_status: 'headers_saved' } as SheetCard;
const run = { run_id: 'run-1', source_sheet_id: 'sheet-1', extraction_revision: 1, mapping_revision: 1, edit_version: 4, status: 'draft', config: { file_id: 'file-1', output_schema_id: 'V1', model: 'qwen3:8b', local_only: true }, approved_at: null, approved_by: null, approved_snapshot: null, rows: [{ source_header_id: 'header-1', standardized_col_id: 'npi', lob_target_id: 'target-npi', status: 'draft', decision_kind: 'mapping', tier_used: 'slm', reasoning_summary: 'Synthetic bounded recommendation.', processing_status: 'done', candidates: [], provenance_json: {} }], metrics: { total: 1, processed: 1, resolved: 1, unresolved: 0, failed: 0, final_sources: { slm: 1 }, attempts: { jev_attempted: 1, qwen_attempted: 1 } } } as SheetRun;
const data = { headers: [{ source_header_id: 'header-1', source_sheet_id: 'sheet-1', raw_header: 'NPI', column_letter: 'A', column_index: 0, normalized_header: 'npi', inferred_data_type: 'string', sample_values: [], neighbor_headers: { left: null, right: null } }], decisions: [], canonical_columns: [{ canonical_id: 'npi', canonical_name: 'PROVIDER_NPI', description: 'Provider NPI', domain: 'Demographics', data_type: 'string', active: true, is_synthetic: false, created_at: '', updated_at: '', default_lob_target_id: 'target-npi' }], lob_targets: [{ lob_target_id: 'target-npi', lob_target_name: 'NPI', lob: 'MEDICAID', entity: 'Provider', state: null, active: true, is_synthetic: false, created_at: '', updated_at: '' }] } as MappingData;
beforeEach(() => {
  vi.resetAllMocks(); window.history.replaceState(null, '', '#workspace?view=mapping&file=file-1&sheet=sheet-1&revision=1');
  vi.mocked(workflow.getSheetCard).mockResolvedValue(card);
  vi.mocked(workflow.ensureSheetRun).mockResolvedValue(run);
  vi.mocked(getMapping).mockResolvedValue(data);
  vi.mocked(workflow.workflowRequest).mockResolvedValue([{ source_header_id: 'header-1', guardrails: [], policy_outcome: 'needs_review' }]);
});

it('requires saved headers and never starts inference for an unconfirmed sheet', async () => {
  vi.mocked(workflow.getSheetCard).mockResolvedValue({ ...card, mapping_enabled: false });
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Save Header');
  expect(workflow.ensureSheetRun).not.toHaveBeenCalled();
});
it('retains all eight columns and saves manual edits as draft without row approvals', async () => {
  const dirty = vi.fn();
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={dirty} />);
  expect(await screen.findAllByRole('columnheader')).toHaveLength(8);
  expect(screen.queryByRole('button', { name: 'Approve A' })).not.toBeInTheDocument();
  expect(screen.getByLabelText('Search Standard column A')).toBeEnabled();
  await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Standard column A' }), 'NO_VALID_MAPPING');
  expect(screen.getByRole('button', { name: 'Save Draft' })).toBeEnabled();
  expect(screen.getByRole('button', { name: 'Approve File Mapping' })).toBeDisabled();
  await waitFor(() => expect(dirty).toHaveBeenCalledWith(true));
});
it('shows truthful final-source counts separately from escalation attempts', () => {
  render(<RunMetrics run={run} />);
  expect(screen.getByLabelText('Qwen / Local Reasoner count')).toHaveAttribute('value', '1');
  expect(screen.getByText(/JEV attempted: 1/)).toBeVisible();
  expect(screen.queryByLabelText('JEV count')).not.toBeInTheDocument();
  expect(screen.getByRole('heading')).toHaveTextContent('Draft');
});
it('keeps running jobs read-only while displaying persisted progress', async () => {
  vi.mocked(workflow.ensureSheetRun).mockResolvedValue({ ...run, status: 'running' });
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  expect(await screen.findByText('Mapping run running: 1/1')).toBeVisible();
  expect(screen.getByRole('combobox', { name: 'Standard column A' })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Re-run Mapping' })).toBeDisabled();
});

it.each(['jev', 'qwen'] as const)('restores the %s Top-K star from saved provenance', async provider => {
  const candidate = { canonical_id: 'npi', canonical_name: 'PROVIDER_NPI', description: 'Provider identifier', business_definition: 'NPI', rank: 1, similarity_score: .9, domain: 'Demographics', data_type: 'string', aliases: [], abbreviations: [], negative_keywords: [], valid_lob_target_ids: ['target-npi'] };
  vi.mocked(workflow.ensureSheetRun).mockResolvedValue({ ...run, rows: [{ ...run.rows[0], candidates: [candidate], provenance_json: { original_advice: { original_recommendation: { recommendation_source: provider, decision: 'map', canonical_id: 'npi', reasoning_summary: 'Saved model proposal.' } } } }] });
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  expect(await screen.findByText(provider === 'jev' ? '★ JEV ·' : '★ QWEN ·')).toBeVisible();
});

it('keeps save, approve and rerun in one wrapping action bar and searches definition keywords', async () => {
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  await screen.findByRole('combobox', { name: 'Standard column A' });
  const actions = screen.getByLabelText('Mapping actions');
  for (const label of ['Save Draft', 'Approve File Mapping', 'Re-run Mapping']) expect(actions).toContainElement(screen.getByRole('button', { name: label }));
  await userEvent.type(screen.getByLabelText('Search Standard column A'), 'Provider');
  expect(screen.getByRole('option', { name: 'PROVIDER_NPI' })).toBeInTheDocument();
});
it('shows actual JEV routing evidence without generating an explanation', async () => {
  vi.mocked(workflow.ensureSheetRun).mockResolvedValue({ ...run, rows: [{ ...run.rows[0], provenance_json: { escalated_to_qwen: true, escalation_reason: 'low_probability', jev_status: 'ok', jev_choice: 'npi', jev_probability: .6, jev_runner_up_probability: .35, routing_threshold: .85, routing_margin: .15 } }] });
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  await userEvent.click(await screen.findByText('Why Qwen was used'));
  expect(screen.getByText(/JEV choice: npi/)).toHaveTextContent('60.0%');
  expect(screen.getByText(/Required probability:/)).toHaveTextContent('85.0%');
  expect(screen.getByText(/JEV supplies no written explanation/)).toBeVisible();
});
it('retries only the requested unresolved column using the saved edit version', async () => {
  const value = { ...run, rows: [{ ...run.rows[0], standardized_col_id: null, lob_target_id: null, decision_kind: null, status: 'needs_review', error: 'Uncertain.' }] };
  vi.mocked(workflow.ensureSheetRun).mockResolvedValue(value);
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  vi.mocked(workflow.workflowRequest).mockImplementation(async (path) => path.endsWith('/retry') ? { ...value, run_id: 'run-2', mapping_revision: 2 } : [{ source_header_id: 'header-1', guardrails: [] }] as never);
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Retry AI A' }));
  await waitFor(() => expect(workflow.workflowRequest).toHaveBeenCalledWith('sheet-runs/run-1/retry', { edit_version: 4, header_ids: ['header-1'] }));
  expect(await screen.findByText('Retry queued for the requested columns. Other saved choices were kept.')).toBeVisible();
});
it('keeps provider inspection buttons beside retry', async () => {
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  const actions = await screen.findByLabelText('Mapping actions');
  for (const name of ['JEV prompts & responses', 'QWEN prompts & responses']) {
    const button = screen.getByRole('button', {name}); expect(actions).toContainElement(button); expect(button).toBeEnabled();
  }
});
it('disables both capture buttons while mapping is running', async () => {
  vi.mocked(workflow.ensureSheetRun).mockResolvedValue({ ...run, status: 'running' });
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  for (const name of ['JEV prompts & responses', 'QWEN prompts & responses']) expect(await screen.findByRole('button', {name})).toBeDisabled();
});

const duplicateRule = { rule_id: 'duplicate_canonical', rule_version: '1', result: 'review', reason_summary: 'Multiple source headers propose this canonical in the active sheet.', overrideable: true };
function duplicateSetup() {
  const second = { ...run.rows[0], source_header_id: 'header-2' };
  const value = { ...run, rows: [run.rows[0], second], metrics: { ...run.metrics, total: 2, processed: 2, resolved: 2 } };
  vi.mocked(getMapping).mockResolvedValue({ ...data, headers: [...data.headers, { ...data.headers[0], source_header_id: 'header-2', column_letter: 'B', column_index: 1, raw_header: 'Federal Identifier' }] });
  vi.mocked(workflow.ensureSheetRun).mockResolvedValue(value);
  vi.mocked(workflow.workflowRequest).mockResolvedValue(value.rows.map(r => ({ source_header_id: r.source_header_id, policy_outcome: 'needs_review', policy_version_id: 'policy', calibrated_confidence: null, raw_confidence: null, confidence_reason: 'Human review.', guardrails: [duplicateRule] })));
  return value;
}
it('names duplicate peers beside approval, highlights affected rows and opens filtered-out details', async () => {
  duplicateSetup();
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  const panel = await screen.findByLabelText('Approval readiness');
  await waitFor(() => expect(panel).toHaveTextContent('PROVIDER_NPI is also selected for B: Federal Identifier'));
  const button = screen.getByRole('button', { name: 'Approve File Mapping' });
  expect(button).toBeDisabled(); expect(button).toHaveAttribute('aria-describedby', 'approval-reasons');
  expect(screen.getByRole('row', { name: 'Mapping column A' })).toHaveClass('mapping-approval-blocked');
  expect(screen.getByRole('row', { name: 'Mapping column B' })).toHaveClass('mapping-approval-blocked');
  await userEvent.type(screen.getByLabelText('Search columns'), 'hidden');
  expect(screen.queryByRole('row', { name: 'Mapping column A' })).not.toBeInTheDocument();
  await userEvent.click(within(panel).getByRole('button', { name: 'Review A: NPI' }));
  expect(screen.getByLabelText('Search columns')).toHaveValue('');
  expect(screen.getByRole('row', { name: 'Mapping column A' })).toBeVisible();
  const details = screen.getByRole('region', { name: 'Mapping details' });
  expect(details).toHaveFocus(); expect(details).toHaveTextContent('Column A: NPI');
  expect(within(details).getByLabelText('Override rule')).toBeVisible();
});
it('does not highlight informational datatype warnings or disable sheet approval for them', async () => {
  vi.mocked(workflow.workflowRequest).mockResolvedValue([{ source_header_id: 'header-1', guardrails: [{ ...duplicateRule, rule_id: 'datatype_compatibility', overrideable: false, reason_summary: 'Source integer; canonical string.' }] }]);
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  await waitFor(() => expect(screen.getByRole('button', { name: 'Approve File Mapping' })).toBeEnabled());
  expect(screen.getByLabelText('Approval readiness')).toHaveTextContent('Ready for your approval');
  expect(screen.getByRole('row', { name: 'Mapping column A' })).not.toHaveClass('mapping-approval-blocked');
  await userEvent.clear(screen.getByLabelText('Reviewer'));
  expect(screen.getByLabelText('Approval readiness')).toHaveTextContent('Enter a reviewer name.');
  expect(screen.getByRole('button', { name: 'Approve File Mapping' })).toBeDisabled();
});
it('retries failed validation without saving changes or invoking AI', async () => {
  vi.mocked(workflow.workflowRequest).mockRejectedValueOnce(new Error('Database unavailable.'));
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  const panel = await screen.findByLabelText('Approval readiness');
  await waitFor(() => expect(panel).toHaveTextContent('Validation could not finish: Database unavailable.'));
  await userEvent.click(within(panel).getByRole('button', { name: 'Retry validation' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Approve File Mapping' })).toBeEnabled());
  expect(workflow.workflowRequest).toHaveBeenCalledTimes(2);
  expect(vi.mocked(workflow.workflowRequest).mock.calls.every(([path, body]) => path.endsWith('/validation') && body === undefined)).toBe(true);
});
it('blocks approval while the just-saved edit version is waiting for validation', async () => {
  let finish: (value: unknown) => void = () => {};
  let validationCalls = 0;
  const checks = [{ source_header_id: 'header-1', guardrails: [] }];
  const updated = { ...run, edit_version: 5, rows: [{ ...run.rows[0], standardized_col_id: null, lob_target_id: null, decision_kind: 'no_mapping' }] };
  vi.mocked(workflow.workflowRequest).mockImplementation(async (path, _body, method) => {
    if (method === 'PUT') return updated;
    validationCalls += 1;
    if (validationCalls === 1) return checks;
    return new Promise(resolve => { finish = resolve; });
  });
  render(<BulkMappingReview fileId="file-1" sheetId="sheet-1" revision={1} onDirtyChange={() => {}} />);
  await waitFor(() => expect(screen.getByRole('button', { name: 'Approve File Mapping' })).toBeEnabled());
  await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Standard column A' }), 'NO_VALID_MAPPING');
  expect(screen.getByLabelText('Approval readiness')).toHaveTextContent('Save Draft to check your latest changes');
  await userEvent.click(screen.getByRole('button', { name: 'Save Draft' }));
  await screen.findByText('Draft saved. No approval has been recorded.');
  expect(screen.getByRole('button', { name: 'Approve File Mapping' })).toBeDisabled();
  expect(screen.getByLabelText('Approval readiness')).toHaveTextContent('Checking the saved mapping');
  finish(checks);
  await waitFor(() => expect(screen.getByRole('button', { name: 'Approve File Mapping' })).toBeEnabled());
});
