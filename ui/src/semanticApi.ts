import { extractionUrl } from './workspaceRoutes';
import { catalogueRequest } from './catalogueApi';

export type SemanticCandidate = {
  canonical_id: string; canonical_name: string; description: string; business_definition: string;
  domain: string; data_type: string; aliases: string[]; abbreviations: string[];
  negative_keywords: string[]; valid_lob_target_ids: string[]; rank: number; similarity_score: number;
  retrieval_method?: string; retrieval_window?: number; rrf_constant?: number; rrf_score?: number;
  cosine_rank?: number; bm25_rank?: number | null; bm25_score?: number;
  cosine_contributed?: boolean; bm25_contributed?: boolean;
};
export type SemanticRow = { source_header_id: string; retrieval_status: 'memory_resolved' | 'memory_conflict' | 'semantic_retrieved' | 'semantic_unavailable'; candidates: SemanticCandidate[]; semantic_index_version_id: string | null; message: string | null };
export type SemanticResult = { rows: SemanticRow[] };
export type SemanticIndex = { semantic_index_version_id: string; catalogue_version_id: string; catalogue_version_number?: number; status: string; embedding_model_name: string; embedding_model_revision: string; embedding_dimension: number; canonical_count: number; index_hash: string };
export type SemanticStatus = { retrieval_method?: string; retrieval_window?: number; rrf_constant?: number; query_mode?: string; status: string; index_status: string; model_available: boolean; catalogue_version_id: string; catalogue_version_number: number; index: SemanticIndex | null; embedding_model_name: string; embedding_model_revision: string; embedding_dimension: number; top_k: number; message: string | null };
export const retrieveSemantic = (fileId: string, sheetId: string, signal?: AbortSignal) => catalogueRequest<SemanticResult>(extractionUrl(`files/${encodeURIComponent(fileId)}/sheets/${encodeURIComponent(sheetId)}/semantic/retrieve`), { method: 'POST', signal });

export async function rebuildSemanticIndex() {
  const result = await catalogueRequest<{ status: string; message?: string; status_detail?: string | null }>('semantic/rebuild', { method: 'POST' });
  if (result?.status !== 'ready') throw new Error(result?.message || result?.status_detail || 'The search index is not ready. Check local Ollama and try again.');
}
