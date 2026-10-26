import { useEffect, useState } from 'react';
import { catalogueRequest } from './catalogueApi';
import type { SemanticStatus } from './semanticApi';

const label = (status: string) => ({ ready: 'Ready', stale: 'Stale', building: 'Building', failed: 'Failed', model_unavailable: 'Model Unavailable' }[status] ?? status);
export default function SemanticSettings() {
  const [data, setData] = useState<SemanticStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [building, setBuilding] = useState(false);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController(); setLoading(true);
    catalogueRequest<SemanticStatus>('semantic/status', { signal: controller.signal }).then(value => { if (!controller.signal.aborted) { setData(value); setError(''); } }).catch(error => { if (!controller.signal.aborted) setError(error.message); }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [attempt]);
  async function rebuild() {
    setBuilding(true); setError('');
    try { const result = await catalogueRequest<{ status: string; message?: string }>('semantic/rebuild', { method: 'POST' }); if (result.status === 'failed') setError(result.message ?? 'Index rebuild failed. Check local Ollama.'); }
    catch (error) { setError(error instanceof Error ? error.message : 'Index rebuild failed.'); }
    finally { setBuilding(false); setAttempt(value => value + 1); }
  }
  return <section className="note-card mb-4" aria-label="Semantic retrieval settings"><h2>Local semantic retrieval</h2><p>BM25 word search and header-only Qwen3 embeddings find candidates. RRF combines their ranks. You review the final shortlist. Scores are search evidence, not mapping confidence.</p>
    {loading && <p role="status">Checking semantic index…</p>}
    {error && <div className="alert alert-danger" role="alert">{error}</div>}
    {data && <dl className="runtime-grid"><dt>Embedding Model</dt><dd>{data.embedding_model_name}</dd><dt>Model Revision</dt><dd>{data.embedding_model_revision}</dd><dt>Embedding Dimension</dt><dd>{data.embedding_dimension}</dd><dt>Catalogue Version</dt><dd>{data.catalogue_version_number}</dd><dt>Indexed Catalogue</dt><dd>{data.index?.catalogue_version_number ?? 'Not indexed'}</dd><dt>Semantic Index Version</dt><dd>{data.index?.semantic_index_version_id ?? 'Not built'}</dd><dt>Search</dt><dd>BM25 + header-only cosine → RRF</dd><dt>Window per search</dt><dd>{data.retrieval_window ?? 10}</dd><dt>Final Top-K</dt><dd>{data.top_k}</dd><dt>Status</dt><dd role="status">{building ? 'Building' : label(data.status)}</dd></dl>}
    {data?.message && <p className="mt-3">{data.message}</p>}
    <div className="d-flex gap-2 mt-3"><button className="btn btn-primary" disabled={building || loading || data?.status === 'building'} onClick={() => void rebuild()}>Rebuild Index</button><button className="btn btn-outline-primary" disabled={building} onClick={() => setAttempt(value => value + 1)}>Refresh semantic status</button></div>
  </section>;
}
