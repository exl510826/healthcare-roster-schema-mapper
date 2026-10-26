import type { SemanticCandidate, SemanticRow } from './semanticApi';
import type { Recommendation } from './reasoningApi';

function rankingLabel(candidate: SemanticCandidate) {
  return candidate.retrieval_method
    ? `Hybrid rank ${candidate.rank} · Cosine ${candidate.similarity_score.toFixed(3)}`
    : `Rank ${candidate.rank} · Similarity ${candidate.similarity_score.toFixed(3)}`;
}

function rankingDetails(candidate: SemanticCandidate) {
  if (!candidate.retrieval_method) return '';
  return `\nBM25 rank ${candidate.bm25_rank ?? 'no word match'} · score ${candidate.bm25_score?.toFixed(4)}; Cosine rank ${candidate.cosine_rank}; RRF ${candidate.rrf_score?.toFixed(6)}; window ${candidate.retrieval_window}; constant ${candidate.rrf_constant}. Only ranks within the window contribute. These are retrieval scores, not mapping confidence.`;
}

export default function SemanticCandidates({ result, selectedId, select, noMapping, disabled, recommendation, reason, accept, reasoningBusy = false, reasoningError }: { result?: SemanticRow; selectedId: string | null; select: (id: string) => void; noMapping: () => void; disabled: boolean; recommendation?: Recommendation; reason?: () => void; accept?: () => void; reasoningBusy?: boolean; reasoningError?: string }) {
  if (!result || result.retrieval_status === 'memory_resolved' || result.retrieval_status === 'memory_conflict') return <span aria-label="No semantic candidates">—</span>;
  return <div className="semantic-candidates">
    {result.retrieval_status === 'semantic_unavailable' && <p className="small">{result.message ?? 'Semantic retrieval unavailable.'}</p>}
    {result.candidates.map(candidate => <button type="button" key={candidate.canonical_id} className={`candidate-chip ${selectedId === candidate.canonical_id ? 'selected' : ''}`} aria-pressed={selectedId === candidate.canonical_id} disabled={disabled} onClick={() => select(candidate.canonical_id)} title={`${rankingLabel(candidate)}${rankingDetails(candidate)} · ${candidate.domain} · ${candidate.data_type}\n${candidate.description}\n${candidate.business_definition}\nAliases: ${candidate.aliases.join(', ')}\nAbbreviations: ${candidate.abbreviations.join(', ')}\nNegative keywords: ${candidate.negative_keywords.join(', ')}\nLOB applicability: ${candidate.valid_lob_target_ids.join(', ') || 'Unrestricted'}`}>
      {recommendation?.decision === 'map' && recommendation.canonical_id === candidate.canonical_id && <span className="ai-recommendation-badge">★ {recommendation.recommendation_source === 'jev' ? 'JEV' : 'QWEN'} · </span>}{selectedId === candidate.canonical_id && <span aria-hidden="true">✓ </span>}{candidate.canonical_name}<small>{rankingLabel(candidate)}</small>{candidate.retrieval_method && <small>BM25 #{candidate.bm25_rank ?? "—"} · Cosine #{candidate.cosine_rank} · RRF {candidate.rrf_score?.toFixed(4)}</small>}
    </button>)}
    <button type="button" className="btn btn-sm btn-outline-secondary mt-2" disabled={disabled} onClick={noMapping}>{recommendation?.decision === 'no_valid_mapping' && '★ ' }NO_VALID_MAPPING</button>
    {reason && result.retrieval_status === 'semantic_retrieved' && <button type="button" className="btn btn-sm btn-outline-primary mt-2" disabled={disabled || reasoningBusy} onClick={reason}>Get AI recommendation</button>}
    {reasoningBusy && <p role="status">JEV → selective local Qwen…</p>}{reasoningError && <p className="small text-danger" role="alert">{reasoningError}</p>}
    {recommendation && <div className="ai-recommendation mt-2"><strong>{recommendation.decision === 'needs_review' ? 'AI: Needs Review' : 'AI proposal'}{recommendation.recommendation_source !== 'needs_review' ? ` · ${recommendation.recommendation_source === 'jev' ? 'JEV' : 'Qwen'}` : ''}</strong><p className="small mb-1">{recommendation.reasoning_summary}</p>
      {recommendation.jev?.probability !== undefined && <small className="d-block">JEV probability (routing evidence): {recommendation.jev.probability.toFixed(3)}</small>}
      {recommendation.qwen?.confidence !== undefined && <small className="d-block">Raw Qwen confidence (uncalibrated): {recommendation.qwen.confidence.toFixed(3)}</small>}
      {recommendation.decision !== 'needs_review' && accept && <button type="button" className="btn btn-sm btn-primary mt-2" disabled={disabled || reasoningBusy} onClick={accept}>Accept {recommendation.recommendation_source === 'jev' ? 'JEV' : 'Qwen'} recommendation</button>}
    </div>}
  </div>;
}
