import type { SourceHeader } from './ingestionApi';
import type { SemanticRow } from './semanticApi';
import type { Recommendation } from './reasoningApi';
import type { Governance, RuleOverride } from './policyApi';

type ApprovalMode = 'manual' | 'automatic_tier_0';

export type MappingDates = {
  status: string; created_at?: string | null; updated_at?: string | null;
  processed_at?: string | null; approved_at?: string | null;
};

export type RosterCountView = 'headers' | 'mapping' | 'lifecycle' | 'header-history' | 'mapping-history';
export type RosterCount = { roster_id: string; count: number };

export type AutoApprovalNotice = {
  run_id: string; file_id: string; sheet_id: string; extraction_revision: number;
  filename: string; sheet_name: string; approved_at: string;
};

export type SheetCard = {
  source_file_id: string; source_sheet_id: string; parent_filename: string; display_filename: string;
  sheet_name: string; sheet_type: string | null; sheet_type_required: boolean;
  source_lob: string | null; output_schema_id: string | null;
  roster_id?: string | null; uploaded_at?: string | null; headers_extracted_at?: string | null;
  headers_saved_at?: string | null; sheet_rejected_at?: string | null;
  header_status: 'pending' | 'extracted_unconfirmed' | 'headers_saved' | 'rejected';
  mapping_enabled: boolean; revision: number; header_row: number | null; header_count: number;
  rejection_reason: string | null; state_version: number;
  header_reuse?: { source_confirmation_id: string; source_file_id: string } | null;
  mapping: (MappingDates & { run_id: string; mapping_revision: number; metrics?: SheetRun['metrics']; approval_mode?: ApprovalMode | null }) | null;
};
export type BulkRow = {
  lob_target_name?: string | null;
  source_header_id: string; standardized_col_id: string | null; lob_target_id: string | null;
  status: string; decision_kind: string | null; tier_used: string; reasoning_summary: string;
  processing_status: string; candidates: SemanticRow['candidates']; error?: string | null;
  recommendation?: Recommendation; provenance_json: Record<string, unknown>; rule_overrides?: RuleOverride[];
  conflict_resolution?: string; memory_conflict?: boolean;
};
export type SheetRun = MappingDates & {
  run_id: string; source_sheet_id: string; extraction_revision: number; mapping_revision: number;
  edit_version: number; status: string; rows: BulkRow[];
  config: { file_id: string; output_schema_id: string | null; model: string; local_only: boolean };
  approved_at: string | null; approved_by: string | null;
  approval_mode?: ApprovalMode | null;
  approved_snapshot: { headers: SourceHeader[]; governance: Governance[] } | null;
  metrics: { total: number; processed: number; resolved: number; unresolved: number; failed: number;
    no_mapping?: number; row_duration_ms?: { p50?: number; p95?: number }; final_sources: Record<string, number>; attempts: Record<string, number> };
  file_id?: string; filename?: string; sheet_name?: string; roster_id?: string | null;
};
export async function workflowRequest<T>(path: string, body?: unknown, method = 'POST', signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/${path}`, body === undefined ? { signal } : {
    method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal,
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : `Request failed (${response.status}). Refresh and try again.`);
  }
  return response.json() as Promise<T>;
}
export const workflowPath = (file: string, sheet: string) => `files/${file}/sheets/${sheet}/workflow`;
export const getSheetCard = (file: string, sheet: string, signal?: AbortSignal) => workflowRequest<SheetCard>(workflowPath(file, sheet), undefined, 'GET', signal);
export const listSheetCards = (schema?: string, offset = 0, signal?: AbortSignal, rosterId = '', exact = false) => workflowRequest<{ cards: SheetCard[]; has_more: boolean }>(`sheet-cards?${new URLSearchParams({ ...(schema !== undefined ? { output_schema_id: schema } : {}), ...(rosterId ? { roster_id: rosterId } : {}), ...(exact ? { roster_id_exact: 'true' } : {}), offset: String(offset) })}`, undefined, 'GET', signal);
export const listRosterCounts = (view: RosterCountView, schema?: string, signal?: AbortSignal) =>
  workflowRequest<RosterCount[]>(`sheet-roster-counts?${new URLSearchParams({ view, ...(schema !== undefined ? { output_schema_id: schema } : {}) })}`, undefined, 'GET', signal);
export const headerAction = (card: SheetCard, action: string, extra: Record<string, unknown> = {}) => workflowRequest<SheetCard>(`${workflowPath(card.source_file_id, card.source_sheet_id)}/${action}`, { expected_revision: card.revision, state_version: card.state_version, ...extra });
export const ensureSheetRun = (card: SheetCard, action = 'ensure', expectedRun?: string) => workflowRequest<SheetRun>(`${workflowPath(card.source_file_id, card.source_sheet_id)}/runs`, { expected_revision: card.revision, action, ...(expectedRun ? { expected_run: expectedRun } : {}) });
export const getSheetRun = (run: string, signal?: AbortSignal) => workflowRequest<SheetRun>(`sheet-runs/${run}`, undefined, 'GET', signal);
export const recentAutoApprovals = (signal?: AbortSignal) => workflowRequest<AutoApprovalNotice[]>('sheet-runs/auto-approvals', undefined, 'GET', signal);
export const downloadUrl = (path: string) => `/api/${path}`;
