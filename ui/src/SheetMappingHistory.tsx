import { useEffect, useState } from 'react';
import { workflowRequest, downloadUrl, listSheetCards } from './sheetWorkflowApi';
import type { SheetRun, SheetCard } from './sheetWorkflowApi';
import { workspaceLink } from './workspaceRoutes';
import { RunMetrics } from './BulkMappingReview';
import MappingHistory from './MappingHistory';

export default function SheetMappingHistory() {
  const [runs, setRuns] = useState<SheetRun[]>([]);
  const [ready, setReady] = useState<SheetCard[]>([]);
  const [error, setError] = useState(''); const [busy, setBusy] = useState(true);
  const [search, setSearch] = useState(''); const [status, setStatus] = useState('all');
  const [schema, setSchema] = useState('all'); const [offset, setOffset] = useState(0);
  const [attempt, setAttempt] = useState(0); const [metrics, setMetrics] = useState('');
  useEffect(() => {
    const controller = new AbortController(); setBusy(true); setError('');
    Promise.all([workflowRequest<SheetRun[]>(`sheet-runs?offset=${offset}`, undefined, 'GET', controller.signal), listSheetCards(undefined, offset, controller.signal)])
      .then(([items, cards]) => { setRuns(items); setReady(cards.cards.filter(c => c.mapping_enabled && !c.mapping)); }).catch(e => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Cannot load mapping history.'); })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [offset, attempt]);
  return <><div className="eyebrow">SHEET REVISION HISTORY</div><h1>Mapping History</h1>
    <p>Each card is a saved sheet mapping revision. Reopening a draft reuses the same job. Edit Mapping creates a new draft from the current approved revision.</p>
    <div className="mapping-filters"><label>Search mapping history<input className="form-control" value={search} onChange={e => setSearch(e.target.value)} /></label><label>Mapping status<select className="form-select" value={status} onChange={e => setStatus(e.target.value)}><option value="all">All statuses</option>{['queued', 'running', 'draft', 'approved', 'failed'].map(s => <option key={s}>{s}</option>)}</select></label><label>LOB Output filter<select className="form-select" value={schema} onChange={e => setSchema(e.target.value)}><option value="all">All outputs</option>{Array.from(new Set(runs.map(r => r.config.output_schema_id || 'Legacy'))).map(s => <option key={s}>{s}</option>)}</select></label><button className="btn btn-outline-primary" onClick={() => setAttempt(x => x + 1)}>Refresh history</button></div>
    {busy && <p role="status">Loading mapping revisions…</p>}{error && <p role="alert" className="alert alert-danger">{error}</p>}
    <div className="roster-cards">{ready.filter(c => `${c.display_filename} ${c.sheet_name}`.toLowerCase().includes(search.toLowerCase()) && status === 'all' && (schema === 'all' || (c.output_schema_id || 'Legacy') === schema)).map(c => <article className="roster-card" key={c.source_sheet_id} aria-label={`Ready for mapping ${c.sheet_name}`}><h2>{c.display_filename}</h2><span className="extraction-status extraction-pending">Ready for Mapping</span><p>Sheet: {c.sheet_name} · {c.header_count} confirmed headers · No mapping run yet</p><a className="btn btn-primary" href={workspaceLink('mapping', c.source_file_id, c.source_sheet_id, c.revision)}>Start Mapping</a></article>)}{runs.filter(r => `${r.filename} ${r.sheet_name}`.toLowerCase().includes(search.toLowerCase()) && (status === 'all' || r.status === status) && (schema === 'all' || (r.config.output_schema_id || 'Legacy') === schema)).map(run => <article className="roster-card" key={run.run_id} aria-label={`Mapping revision M${run.mapping_revision} ${run.sheet_name}`}><h2>{run.filename}</h2><span className={`extraction-status extraction-${run.status === 'approved' ? 'extracted' : run.status === 'failed' ? 'rejected' : 'pending'}`}>{run.status === 'approved' ? run.approval_mode === 'automatic_tier_0' ? '✓ Auto-approved (Tier 0)' : '✓ Mapping Approved' : run.status === 'failed' ? '⚠ Mapping Failed' : '◷ Under Review'}</span><p>Sheet: {run.sheet_name} · H{run.extraction_revision}/M{run.mapping_revision} · {run.metrics.total} headers · {run.metrics.unresolved} unresolved</p><div className="workspace-actions"><a className="btn btn-primary" href={`${workspaceLink('mapping', run.file_id, run.source_sheet_id, run.extraction_revision)}&run=${run.run_id}`}>{run.status === 'approved' ? 'View / Edit Mapping' : 'Continue Editing'}</a><button className="btn btn-outline-primary" onClick={() => setMetrics(metrics === run.run_id ? '' : run.run_id)}>Metrics</button>{run.status === 'approved' && ['xlsx', 'json'].map(format => <a key={format} className="btn btn-outline-primary" href={downloadUrl(`sheet-runs/${run.run_id}/export?format=${format}`)} download>Mapping {format === 'xlsx' ? 'Excel' : 'JSON'}</a>)}</div>{metrics === run.run_id && <RunMetrics run={run} />}</article>)}</div>
    {!busy && !runs.length && !ready.length && <p className="note-card">No sheet mapping jobs yet. Save a sheet's headers, then open Manual Mapping.</p>}
    <div className="workspace-actions mt-3"><button className="btn btn-outline-primary" disabled={busy || offset === 0} onClick={() => setOffset(x => Math.max(0, x - 50))}>Previous revisions</button><span>Page {offset / 50 + 1}</span><button className="btn btn-outline-primary" disabled={busy || runs.length < 50} onClick={() => setOffset(x => x + 50)}>More revisions</button></div>
    <details className="mt-4"><summary>Legacy mapping history and audit</summary><MappingHistory /></details>
  </>;
}
