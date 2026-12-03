import { useEffect, useState } from 'react';
import { workflowRequest, downloadUrl } from './sheetWorkflowApi';
import type { SheetRun } from './sheetWorkflowApi';
import { workspaceLink } from './workspaceRoutes';
import { RunMetrics } from './BulkMappingReview';
import MappingHistory from './MappingHistory';
import MetricFilters from './MetricFilters';

const statuses = { approved: 'Approved', failed: 'Failed', draft: 'Earlier draft' };
const statusOptions = Object.entries(statuses).map(([value, label]) => ({ value, label }));
const metricOptions = [{ value: 'all', label: 'All revisions on this page' }, ...statusOptions];
const pageSize = 50;
const matchesStatus = (run: SheetRun, status: string) => status === 'all' || run.status === status;

export default function SheetMappingHistory() {
  const [runs, setRuns] = useState<SheetRun[]>([]);
  const [error, setError] = useState(''); const [busy, setBusy] = useState(true);
  const [search, setSearch] = useState(''); const [status, setStatus] = useState('all');
  const [schema, setSchema] = useState('all'); const [offset, setOffset] = useState(0);
  const [attempt, setAttempt] = useState(0); const [metrics, setMetrics] = useState('');
  const [legacy, setLegacy] = useState(false);

  useEffect(() => {
    const controller = new AbortController(); setBusy(true); setError('');
    workflowRequest<SheetRun[]>(`sheet-runs?historical=true&offset=${offset}`, undefined, 'GET', controller.signal)
      .then(items => { if (!controller.signal.aborted) setRuns(items); })
      .catch(e => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Cannot load past mappings.'); })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [offset, attempt]);

  const outputs = Array.from(new Set(runs.map(run => run.config.output_schema_id || 'Legacy')));
  const matchingFilters = runs.filter(run => `${run.filename} ${run.sheet_name}`.toLowerCase().includes(search.trim().toLowerCase())
    && (schema === 'all' || (run.config.output_schema_id || 'Legacy') === schema));
  const visible = matchingFilters.filter(run => matchesStatus(run, status));

  return <><h1>Past Mappings</h1>
    <p className="page-intro">Find approved mappings, previous drafts, and failed runs. Download approved mappings for your records.</p>
    <MetricFilters label="Past mapping filters" items={matchingFilters} options={metricOptions} value={status} onChange={setStatus} matches={matchesStatus} />
    <div className="mapping-filters">
      <label>Search past mappings<input className="form-control" value={search} onChange={event => setSearch(event.target.value)} /></label>
      <label>Mapping status<select className="form-select" value={status} onChange={event => setStatus(event.target.value)}><option value="all">All statuses</option>{statusOptions.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
      <label>Filter by output format<select className="form-select" value={schema} onChange={event => setSchema(event.target.value)}><option value="all">All outputs</option>{outputs.map(id => <option key={id} value={id}>{id.replaceAll('_', ' ')}</option>)}</select></label>
    </div>
    <div className="workspace-actions mb-3"><button className="btn btn-outline-primary" disabled={busy} onClick={() => setAttempt(value => value + 1)}>Refresh history</button></div>
    {busy && <p role="status">Loading past mappings…</p>}{error && <p role="alert" className="alert alert-danger">{error}</p>}
    {!busy && !error && !visible.length && <p className="note-card">{runs.length ? 'No past mappings on this page match your filters.' : 'No past mappings on this page.'}</p>}
    {!busy && !error && <div className="roster-cards">{visible.map(run => <article className="roster-card" key={run.run_id} aria-label={`Mapping revision M${run.mapping_revision} ${run.sheet_name}`}>
      <h2>{run.filename}</h2>
      <span className={`extraction-status extraction-${run.status === 'approved' ? 'extracted' : run.status === 'failed' ? 'rejected' : 'pending'}`}>
        {run.status === 'approved' ? run.approval_mode === 'automatic_tier_0' ? '✓ Auto-approved (Tier 0)' : '✓ Mapping Approved' : run.status === 'failed' ? 'Mapping failed' : 'Earlier draft'}
      </span>
      <p>Sheet <strong>{run.sheet_name}</strong> · H{run.extraction_revision}/M{run.mapping_revision} · {run.metrics.total} columns · {run.metrics.unresolved} unresolved</p>
      <div className="workspace-actions">
        <a className="btn btn-primary" href={`${workspaceLink('mapping', run.file_id, run.source_sheet_id, run.extraction_revision)}&run=${run.run_id}`}>View Mapping</a>
        <button className="btn btn-outline-primary" aria-expanded={metrics === run.run_id} onClick={() => setMetrics(metrics === run.run_id ? '' : run.run_id)}>Metrics</button>
        {run.status === 'approved' && ['xlsx', 'json'].map(format => <a key={format} className="btn btn-outline-primary" href={downloadUrl(`sheet-runs/${run.run_id}/export?format=${format}`)} download>Mapping {format === 'xlsx' ? 'Excel' : 'JSON'}</a>)}
      </div>
      {metrics === run.run_id && <RunMetrics run={run} />}
    </article>)}</div>}
    {(offset > 0 || runs.length === pageSize) && <div className="workspace-actions mt-3">
      <button className="btn btn-outline-primary" disabled={busy || offset === 0} onClick={() => setOffset(value => Math.max(0, value - pageSize))}>Previous revisions</button>
      <span>Page {offset / pageSize + 1}</span>
      <button className="btn btn-outline-primary" disabled={busy || runs.length < pageSize} onClick={() => setOffset(value => value + pageSize)}>More revisions</button>
    </div>}
    <details className="mt-4" onToggle={event => setLegacy(event.currentTarget.open)}><summary>Legacy mapping history and audit</summary>{legacy && <MappingHistory />}</details>
  </>;
}
