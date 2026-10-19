import { extractionUrl } from './workspaceRoutes';
import type { CanonicalColumn, LobTarget } from './api';
import type { SourceHeader } from './ingestionApi';
import type { MemoryTier } from './memoryApi';
import type { RuleOverride } from './policyApi';

export type MappingStatus = 'unmapped' | 'draft' | 'approved' | 'rejected' | 'no_mapping';
export type Decision = {
  mapping_decision_id: string; source_header_id: string; standardized_col_id: string | null;
  lob_target_id: string | null; status: Exclude<MappingStatus, 'unmapped'>;
  tier_used: 'manual' | MemoryTier | 'jev' | 'slm'; reasoning_summary: string; confidence: null; reviewed_at: string | null;
  provenance_json?: { decision_kind?: string; [key: string]: unknown } | null;
  standardized_col_name: string | null; lob_target_name: string | null;
  catalogue_version_id?: string; catalogue_version_number?: number;
  revision_number?: number;
};
export type DecisionInput = Pick<Decision, 'source_header_id' | 'standardized_col_id' | 'lob_target_id' | 'status' | 'revision_number'> & { accept_memory?: boolean; accept_semantic?: boolean; accept_ai?: boolean; recommendation_token?: string; lob_target_override?: boolean; policy_version_id?: string; rule_overrides?: RuleOverride[] };
export type MappingData = {
  source_lob?: string; output_schema_id?: string; output_schema_version?: number;
  headers: SourceHeader[]; decisions: Decision[]; canonical_columns: CanonicalColumn[]; lob_targets: LobTarget[];
};
const base = (fileId: string, sheetId: string) => `/api/files/${encodeURIComponent(fileId)}/sheets/${encodeURIComponent(sheetId)}/mapping`;

async function readResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: unknown } | null;
    throw Object.assign(new Error(typeof payload?.detail === 'string' ? payload.detail
      : response.status === 503 ? 'Database unavailable. Check the local backend and try again.'
      : `Mapping request failed (HTTP ${response.status}). Check the selections and reload if needed.`), { status: response.status });
  }
  return response.json() as Promise<T>;
}

async function fetchMapping(url: string, options: RequestInit = {}) {
  try { return await fetch(extractionUrl(url), options); }
  catch (error) {
    if (options.signal?.aborted) throw error;
    throw new Error('Cannot reach the backend. Check that the local application is running, then retry.');
  }
}

export async function getMapping(fileId: string, sheetId: string, signal?: AbortSignal) {
  return readResponse<MappingData>(await fetchMapping(base(fileId, sheetId), { signal }));
}

export async function saveMappings(fileId: string, sheetId: string, decisions: DecisionInput[], signal?: AbortSignal, approvalMode?: 'individual' | 'bulk') {
  return readResponse<MappingData>(await fetchMapping(base(fileId, sheetId), {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ decisions, ...(approvalMode ? { approval_mode: approvalMode } : {}) }), signal,
  }));
}

export async function downloadMappings(fileId: string, sheetId: string, format: 'csv' | 'json') {
  const response = await fetchMapping(`${base(fileId, sheetId)}/export?format=${format}`);
  if (!response.ok) { await readResponse(response); return; }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a'); link.href = url; link.download = `mappings-${sheetId}.${format}`;
  document.body.append(link); link.click(); link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
