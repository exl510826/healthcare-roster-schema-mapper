import type { Decision, DecisionInput, MappingData, MappingStatus } from './mappingApi';
import type { SourceHeader } from './ingestionApi';
import type { MemorySuggestion, MemoryTier } from './memoryApi';
import type { Recommendation } from './reasoningApi';
import type { RuleOverride } from './policyApi';

export const NO_MAPPING = 'NO_VALID_MAPPING';
export type MappingRow = SourceHeader & {
  standardized_col_id: string | null; lob_target_id: string | null; status: MappingStatus;
  reasoning_summary: string; tier_used: 'manual' | MemoryTier | 'jev' | 'slm' | null; confidence: null;
  accept_memory?: boolean; memory_negative?: boolean;
  accept_semantic?: boolean;
  accept_ai?: boolean; recommendation_token?: string; lob_target_override?: boolean;
  lob_default_warning?: string | null;
  revision_number?: number;
  rule_overrides?: RuleOverride[];
};

export function createMappingRows(data: MappingData): MappingRow[] {
  const saved = new Map(data.decisions.map(decision => [decision.source_header_id, decision]));
  return data.headers.map<MappingRow>(header => {
    const decision = saved.get(header.source_header_id);
    return { ...header, standardized_col_id: decision?.standardized_col_id ?? null,
      lob_target_id: decision?.lob_target_id ?? null, status: decision?.status ?? 'unmapped',
      reasoning_summary: decision?.reasoning_summary ?? 'No saved mapping.',
      tier_used: decision?.tier_used ?? null, confidence: null, revision_number: decision ? decision.revision_number ?? 1 : 0,
      accept_memory: !!decision?.tier_used.startsWith('tier_'), memory_negative: decision?.provenance_json?.decision_kind === 'no_mapping', accept_semantic: decision?.provenance_json?.source === 'semantic_retrieval' };
  }).sort((a, b) => a.column_index - b.column_index);
}

export function editMappingRow(row: MappingRow, field: 'standardized_col_id' | 'lob_target_id', value: string): MappingRow {
  row = { ...row, rule_overrides: [], accept_memory: false, memory_negative: false, accept_ai: false,
    lob_target_override: field === 'lob_target_id', accept_semantic: field === 'lob_target_id' && !!row.accept_semantic };
  if (field === 'standardized_col_id' && value === NO_MAPPING) return {
    ...row, standardized_col_id: null, lob_target_id: null, status: 'no_mapping',
    tier_used: 'manual', reasoning_summary: 'User selected NO_VALID_MAPPING.',
  };
  return { ...row, [field]: value || null, status: 'draft', tier_used: 'manual',
    reasoning_summary: 'Manually selected by user.' };
}

export function approvalProblem(row: MappingRow): string | null {
  if (row.memory_negative && row.status === 'draft') return null;
  if (row.status === 'no_mapping') return 'NO_VALID_MAPPING is saved as No Mapping and does not need approval.';
  if (!row.standardized_col_id || !row.lob_target_id) return 'Choose both a standardized column and a LOB target.';
  return null;
}

export function reviewMappingRow(row: MappingRow, status: 'approved' | 'rejected'): MappingRow {
  if (row.memory_negative && status === 'approved') return { ...row, status: 'no_mapping' };
  if (row.accept_ai) return { ...row, status: row.memory_negative ? 'no_mapping' : status };
  if (row.accept_semantic) return { ...row, status };
  if (row.accept_memory) return { ...row, status: row.memory_negative ? 'no_mapping' : status };
  return { ...row, status, tier_used: 'manual',
    reasoning_summary: status === 'rejected' ? 'Mapping rejected by user.' : 'Manually selected by user.' };
}

export function rowChanged(row: MappingRow, original: MappingRow | undefined): boolean {
  return !original || JSON.stringify(row.rule_overrides ?? []) !== JSON.stringify(original.rule_overrides ?? []) || !!row.accept_ai !== !!original.accept_ai || !!row.accept_semantic !== !!original.accept_semantic || ['standardized_col_id', 'lob_target_id', 'status'].some(key =>
    row[key as keyof MappingRow] !== original[key as keyof MappingRow]);
}

export function changedDecisions(rows: MappingRow[], originals: MappingRow[]): DecisionInput[] {
  const saved = new Map(originals.map(row => [row.source_header_id, row]));
  return rows.filter(row => rowChanged(row, saved.get(row.source_header_id))).map(row => ({
    source_header_id: row.source_header_id, standardized_col_id: row.standardized_col_id,
    lob_target_id: row.lob_target_id, status: row.status === 'unmapped' ? 'draft' : row.status,
    revision_number: saved.get(row.source_header_id)?.revision_number ?? 0,
    ...(row.accept_memory ? { accept_memory: true } : {}),
    ...(row.accept_semantic ? { accept_semantic: true } : {}),
    ...(row.accept_ai ? { accept_ai: true } : {}),
    ...(row.recommendation_token ? { recommendation_token: row.recommendation_token } : {}),
    ...(row.lob_target_override ? { lob_target_override: true } : {}),
    ...(row.rule_overrides?.length ? { rule_overrides: row.rule_overrides } : {}),
  }));
}

export function applyMemorySuggestion(row: MappingRow, suggestion: MemorySuggestion | undefined): MappingRow {
  if (!suggestion || suggestion.resolution !== 'matched' || row.status !== 'unmapped') return row;
  return { ...row, standardized_col_id: suggestion.standardized_col_id ?? null,
    lob_target_id: suggestion.lob_target_id ?? null, status: 'draft', tier_used: suggestion.tier,
    reasoning_summary: suggestion.reasoning_summary ?? 'Approved mapping memory.', accept_memory: true,
    memory_negative: suggestion.decision_kind === 'no_mapping' };
}

export function selectSemanticCandidate(row: MappingRow, canonicalId: string): MappingRow {
  return { ...row, standardized_col_id: canonicalId, status: 'draft', tier_used: 'manual',
    accept_semantic: !row.recommendation_token, accept_ai: false, accept_memory: false, memory_negative: false,
    reasoning_summary: 'Manually selected from semantic Top-K candidates.' };
}

export function acceptRecommendation(row: MappingRow, result: Recommendation): MappingRow {
  if (result.decision === 'needs_review' || !result.recommendation_token) return row;
  return { ...row, standardized_col_id: result.canonical_id, lob_target_id: result.default_lob_target_id ?? null,
    status: 'draft', tier_used: result.recommendation_source === 'jev' ? 'jev' : 'slm',
    reasoning_summary: result.reasoning_summary, accept_ai: true, accept_semantic: false,
    accept_memory: false, memory_negative: result.decision === 'no_valid_mapping',
    recommendation_token: result.recommendation_token, lob_target_override: false,
    lob_default_warning: result.lob_default_warning };
}

export function withLobDefault(row: MappingRow, target: string | null, warning?: string | null): MappingRow {
  return { ...row, lob_target_id: target, lob_target_override: false, lob_default_warning: warning };
}

export function savedDecisionName(row: MappingRow, decisions: Decision[]) {
  return decisions.find(decision => decision.source_header_id === row.source_header_id);
}
