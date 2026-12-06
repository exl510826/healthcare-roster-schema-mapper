import { useEffect, useState } from 'react';
import { workflowRequest, downloadUrl } from './sheetWorkflowApi';
import type { SheetRun } from './sheetWorkflowApi';
import { workspaceLink } from './workspaceRoutes';
import { RunMetrics } from './BulkMappingReview';
import MappingHistory from './MappingHistory';
import MetricFilters from './MetricFilters';
import SheetSearch, { initialSheetSearch, matchesSheetName, RosterIdFilterCard } from './SheetSearch';
import type { SheetSearchValue } from './SheetSearch';
import { MappingSheetDates } from './SheetDates';
import RosterCardHeading from './RosterCardHeading';

const statuses = { approved: 'Approved', failed: 'Failed', draft: 'Earlier draft' };
const statusOptions = Object.entries(statuses).map(([value, label]) => ({ value, label }));
const metricOptions = [{ value: 'all', label: 'All revisions on this page' }, ...statusOptions];
const pageSize = 50;
const matchesStatus = (run: SheetRun, status: string) => status === 'all' || run.status === status;

export default function SheetMappingHistory() {
  const [runs, setRuns] = useState<SheetRun[]>([]);
  const [error, setError] = useState(''); const [busy, setBusy] = useState(true);
  const [search, setSearch] = useState(initialSheetSearch); const [status, setStatus] = useState('all');
  const [schema, setSchema] = useState('all'); const [offset, setOffset] = useState(0);
  const [attempt, setAttempt] = useState(0); const [metrics, setMetrics] = useState('');
  const [legacy, setLegacy] = useState(false);
  const rosterId = search.field === 'roster_id' ? search.query.trim() : '';
  const exact = search.field === 'roster_id' && !!search.exact;
  function changeSearch(value: SheetSearchValue) { setSearch(value); setOffset(0); }

  useEffect(() => {
    const controller = new AbortController(); setBusy(true); setError('');
    const query = new URLSearchParams({ historical: 'true', offset: String(offset), ...(rosterId ? { roster_id: rosterId } : {}), ...(exact ? { roster_id_exact: 'true' } : {}) });
    workflowRequest<SheetRun[]>(`sheet-runs?${query}`, undefined, 'GET', controller.signal)
      .then(items => { if (!controller.signal.aborted) setRuns(items); })
      .catch(e => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Cannot load past mappings.'); })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [offset, attempt, rosterId, exact]);

  const outputs = Array.from(new Set(runs.map(run => run.config.output_schema_id || 'Legacy')));
  const matchingFilters = runs.filter(run => matchesSheetName(search, `${run.filename} ${run.sheet_name}`)
    && (schema === 'all' || (run.config.output_schema_id || 'Legacy') === schema));
  const visible = matchingFilters.filter(run => matchesStatus(run, status));

  return <><h1>Past Mappings</h1>
    <p className="page-intro">Find approved mappings, previous drafts, and failed runs. Download approved mappings for your records.</p>
    <MetricFilters label="Past mapping filters" items={matchingFilters} options={metricOptions} value={status} onChange={setStatus} matches={matchesStatus}
      leadingFilter={<RosterIdFilterCard value={search} onChange={changeSearch} view="mapping-history" schema={schema === 'all' ? undefined : schema === 'Legacy' ? '' : schema} refreshKey={attempt} />} />
    <div className="mapping-filters">
      <SheetSearch value={search} onChange={changeSearch} />
      <label>Mapping status<select className="form-select" value={status} onChange={event => setStatus(event.target.value)}><option value="all">All statuses</option>{statusOptions.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
      <label>Filter by output format<select className="form-select" value={schema} onChange={event => setSchema(event.target.value)}><option value="all">All outputs</option>{outputs.map(id => <option key={id} value={id}>{id.replaceAll('_', ' ')}</option>)}</select></label>
    </div>
    <div className="workspace-actions mb-3"><button className="btn btn-outline-primary" disabled={busy} onClick={() => setAttempt(value => value + 1)}>Refresh history</button></div>
    {busy && <p role="status">Loading past mappings…</p>}{error && <p role="alert" className="alert alert-danger">{error}</p>}
    {!busy && !error && !visible.length && <p className="note-card">{runs.length ? 'No past mappings on this page match your filters.' : 'No past mappings on this page.'}</p>}
    {!busy && !error && <div className="roster-cards">{visible.map(run => <article className="roster-card" key={run.run_id} aria-label={`Mapping revision M${run.mapping_revision} ${run.sheet_name}`}>
      <RosterCardHeading filename={run.filename} rosterId={run.roster_id} />
      <span className={`extraction-status extraction-${run.status === 'approved' ? 'extracted' : run.status === 'failed' ? 'rejected' : 'pending'}`}>
        {run.status === 'approved' ? run.approval_mode === 'automatic_tier_0' ? '✓ Auto-approved (Tier 0)' : '✓ Mapping Approved' : run.status === 'failed' ? 'Mapping failed' : 'Earlier draft'}
      </span>
      <p>Sheet <strong>{run.sheet_name}</strong> · H{run.extraction_revision}/M{run.mapping_revision} · {run.metrics.total} columns · {run.metrics.unresolved} unresolved</p>
      <div className="mb-3"><MappingSheetDates mapping={run} /></div>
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
