import { catalogueRequest } from './catalogueApi';

export type HistoryFilters = { include_archived?: string; raw_header: string; filename: string; sheet: string; roster_id?: string; status: string; canonical_id: string; lob_target_id: string; catalogue_version_id: string; start_date: string; end_date: string };
export const emptyHistoryFilters = (): HistoryFilters => ({ raw_header: '', filename: '', sheet: '', roster_id: '', status: '', canonical_id: '', lob_target_id: '', catalogue_version_id: '', start_date: '', end_date: '' });
export type HistoryRecord = {
  mapping_decision_id: string; source_header_id: string; source_file_id: string; source_sheet_id: string;
  original_filename: string; sheet_name: string; raw_header: string; column_letter: string;
  roster_id?: string | null;
  standardized_col_id: string | null; standardized_col_name: string | null; lob_target_id: string | null; lob_target_name: string | null;
  status: string; revision_number: number; catalogue_version_id: string; catalogue_version_number: number;
  updated_at: string; reviewed_at: string | null; tier_used: string; confidence: number | null;
  source_header_active: boolean; extraction_revision: number; superseded_at: string | null;
};
export type AuditEvent = {
  audit_event_id: string; operation_id: string; event_type: string; actor_type: string; actor_id: string | null;
  created_at: string; before_state: Record<string, unknown> | null; after_state: Record<string, unknown> | null;
  metadata: { backfilled?: boolean; bulk_operation?: boolean; selected_count?: number } | null;
};
export type HistoryPage = { items: HistoryRecord[]; total: number; status_counts?: Record<string, number>; page: number; page_size: number; audit_boundary: string };
export type EventPage = { items: AuditEvent[]; total: number; page: number; page_size: number };
export const historyQuery = (filters: HistoryFilters) => new URLSearchParams(Object.entries(filters).filter(([, value]) => value));
export const getHistory = (filters: HistoryFilters, page: number, pageSize: number, signal?: AbortSignal) =>
  catalogueRequest<HistoryPage>(`mapping-history?${historyQuery(filters)}&page=${page}&page_size=${pageSize}`, { signal });
export const getHistoryDetail = (id: string, signal?: AbortSignal) => catalogueRequest<HistoryRecord>(`mapping-history/${id}`, { signal });
export const getHistoryEvents = (id: string, page = 1, signal?: AbortSignal) => catalogueRequest<EventPage>(`mapping-history/${id}/events?page=${page}&page_size=50`, { signal });

export async function downloadHistory(filters: HistoryFilters, format: 'csv' | 'json') {
  const response = await fetch(`/api/mapping-history/export?${historyQuery(filters)}&format=${format}`);
  if (!response.ok) throw new Error('History export failed. Retry after checking the backend.');
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a'); link.href = url; link.download = `mapping-history.${format}`;
  document.body.append(link); link.click(); link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function auditDiff(before: Record<string, unknown> | null, after: Record<string, unknown> | null) {
  return [...new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})])]
    .filter(key => JSON.stringify(before?.[key] ?? null) !== JSON.stringify(after?.[key] ?? null))
    .map(key => ({ key, before: before?.[key] ?? null, after: after?.[key] ?? null }));
}
