import { extractionUrl } from './workspaceRoutes';
import { catalogueRequest } from './catalogueApi';

export type MemoryTier = 'tier_0' | 'tier_1' | 'tier_2' | 'tier_3';
export type MemorySuggestion = {
  source_header_id: string; resolution: 'matched' | 'conflict' | 'no_match' | 'skipped';
  tier: MemoryTier | null; decision_kind?: 'mapping' | 'no_mapping';
  standardized_col_id?: string | null; lob_target_id?: string | null;
  reasoning_summary?: string; evidence?: { support_count?: number; structure_overlap_score?: number };
  outcomes?: { decision_kind: string; canonical_id: string | null; lob_target_id: string | null }[];
};
export type MemoryResult = {
  suggestions: MemorySuggestion[]; summary: Record<string, number>;
  context: { filename_parse_status: string; lob: string | null; state: string | null; roster_id: string | null; provider_name: string | null };
};
export type RegistryEntry = {
  tier3_staging_id?: string; tier3_mapping_id?: string; normalized_header: string;
  canonical_id: string | null; lob_target_id: string | null; decision_kind: 'mapping' | 'no_mapping';
  output_schema_id?: string | null;
  lob: string | null; state: string | null; provider_name: string | null;
  discovered_by?: string; reasoning_summary?: string; review_status?: 'pending' | 'approved' | 'rejected';
  active?: boolean; created_at: string;
  decision_source?: 'jev' | 'qwen'; jev_model?: string | null; model_name?: string | null;
  occurrence_count?: number; candidate_rank?: number | null; semantic_index_version_id?: string | null;
};
export type StagingInput = Pick<RegistryEntry, 'normalized_header' | 'canonical_id' | 'lob_target_id' | 'decision_kind' | 'lob' | 'state' | 'provider_name' | 'reasoning_summary'>;
export const resolveMemory = (fileId: string, sheetId: string, signal?: AbortSignal) => catalogueRequest<MemoryResult>(extractionUrl(`files/${encodeURIComponent(fileId)}/sheets/${encodeURIComponent(sheetId)}/memory/resolve`), { method: 'POST', signal });
export const memoryTierLabel = (tier: string | null | undefined) => tier?.startsWith('tier_') ? `Tier ${tier.slice(-1)}` : tier === 'manual' ? 'Manual' : tier === 'jev' ? 'JEV' : tier === 'slm' ? 'Qwen' : '—';
