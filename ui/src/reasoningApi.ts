import { extractionUrl } from './workspaceRoutes';
import { catalogueRequest } from './catalogueApi';
import type { SemanticRow } from './semanticApi';

export type Recommendation = SemanticRow & {
  recommendation_source: 'jev' | 'qwen' | 'needs_review';
  decision: 'map' | 'no_valid_mapping' | 'needs_review'; canonical_id: string | null;
  reasoning_summary: string; recommendation_token?: string;
  default_lob_target_id?: string | null; lob_default_warning?: string | null;
  jev?: { status: string; probability?: number }; qwen?: { confidence?: number };
};
export type LobDefault = { default_lob_target_id: string | null; allowed_lob_target_ids: string[]; lob_default_warning: string | null };
export const getLobDefault = (id: string) => catalogueRequest<LobDefault>(`canonical-columns/${encodeURIComponent(id)}/lob-default`);
export const reasonHeader = (file: string, sheet: string, header: string) => catalogueRequest<Recommendation>(extractionUrl(`files/${encodeURIComponent(file)}/sheets/${encodeURIComponent(sheet)}/reason`), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ source_header_id: header }) });
