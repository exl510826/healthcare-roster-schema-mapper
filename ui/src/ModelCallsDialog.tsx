import { useEffect, useRef, useState } from 'react';
import { downloadUrl, workflowRequest } from './sheetWorkflowApi';

export type ModelCalls = {
  run_id: string; provider: 'jev' | 'qwen'; extraction_revision: number; mapping_revision: number; notice: string;
  columns: { source_header_id: string; column_letter: string; raw_header: string; tier: string; call_count: number; note: string }[];
  calls: { request_id: string; header_ids: string[]; attempt: number; status: string; latency_ms: number | null;
    timeout_seconds: number; started_at: string; inherited: boolean; mapping_revision: number; request: unknown; response: unknown }[];
};

export default function ModelCallsDialog({ runId, provider, close }: { runId: string; provider: 'jev' | 'qwen'; close: () => void }) {
  const [data, setData] = useState<ModelCalls | null>(null);
  const [error, setError] = useState('');
  const [column, setColumn] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const popup = dialog.current;
    popup?.showModal();
    closeButton.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { popup?.close(); document.body.style.overflow = previousOverflow; previous?.focus(); };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    workflowRequest<ModelCalls>(`sheet-runs/${runId}/model-calls?provider=${provider}`, undefined, 'GET', controller.signal)
      .then(value => { if (!controller.signal.aborted) setData(value); })
      .catch(e => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Unable to load saved model calls.'); });
    return () => controller.abort();
  }, [runId, provider]);
  const calls = data?.calls.filter(call => !column || call.header_ids.includes(column)) || [];
  return <dialog ref={dialog} className="model-calls-dialog" aria-labelledby="model-calls-title" onCancel={e => { e.preventDefault(); close(); }} onClick={e => { if (e.target === dialog.current) { const rect = dialog.current.getBoundingClientRect(); if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom) close(); } }}>
    <div className="model-calls-heading"><h2 id="model-calls-title">{provider.toUpperCase()} prompts &amp; responses</h2><button ref={closeButton} type="button" className="btn btn-outline-secondary" onClick={close}>Close</button></div>
    {error && <p className="alert alert-danger" role="alert">{error}</p>}
    {!data && !error && <p role="status">Loading saved calls…</p>}
    {data && <>
      <p>Header revision H{data.extraction_revision} · Mapping revision M{data.mapping_revision}</p><p>{data.notice}</p>
      <div className="workspace-actions mb-3">{(['txt', 'md'] as const).map(format => <a key={format} className="btn btn-outline-primary" href={downloadUrl(`sheet-runs/${runId}/model-calls/download?provider=${provider}&format=${format}`)} download>Download .{format}</a>)}</div>
      <label className="d-block">Show calls for column<select className="form-select" value={column} onChange={e => setColumn(e.target.value)}><option value="">All columns</option>{data.columns.map(c => <option key={c.source_header_id} value={c.source_header_id}>{c.column_letter}: {c.raw_header || '[Blank]'}</option>)}</select></label>
      <details className="my-3"><summary>All columns: why a model was called or skipped</summary><ul>{data.columns.map(c => <li key={c.source_header_id}><strong>{c.column_letter}: {c.raw_header || '[Blank]'}</strong> · {c.call_count} captured calls · {c.note}</li>)}</ul></details>
      {!calls.length && <p role="status">No captured calls{column ? ' for this column' : ''}. Approved memory can skip AI. Older prompts cannot be recreated.</p>}
      {calls.map((call, i) => <section className="model-call-card" key={call.request_id} aria-label={`Captured call ${i + 1}`}>
        <h3>Call {i + 1} · {call.status} · attempt {call.attempt}</h3>
        <p>{call.header_ids.map((id, index) => { const c = data.columns.find(c => c.source_header_id === id); return c ? `h${index} = ${c.column_letter}: ${c.raw_header}` : id; }).join(' · ')}</p>
        <p>{call.started_at} UTC · {call.latency_ms === null ? 'Duration unavailable' : `${Math.round(call.latency_ms)} ms`} · Time limit {Math.round(call.timeout_seconds)} s{call.inherited ? ` · Kept from earlier M${call.mapping_revision}` : ''}</p>
        <details><summary>Call ID</summary><code>{call.request_id}</code></details>
        <h4>Request / prompt</h4><pre>{JSON.stringify(call.request, null, 2)}</pre>
        <h4>Visible response</h4><pre>{JSON.stringify(call.response, null, 2)}</pre>
        {call.status === 'timeout' && <p className="alert alert-warning">The time limit was reached. No complete answer was received. Other files can continue; review this column or retry it explicitly.</p>}
      </section>)}
    </>}
  </dialog>;
}
