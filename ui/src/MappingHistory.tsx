import { workspaceLink } from './workspaceRoutes';
import { useEffect, useState } from 'react';
import { catalogueRequest } from './catalogueApi';
import type { Version } from './catalogueApi';
import { auditDiff, downloadHistory, emptyHistoryFilters, getHistory, getHistoryDetail, getHistoryEvents } from './historyApi';
import type { AuditEvent, EventPage, HistoryFilters, HistoryPage, HistoryRecord } from './historyApi';
import { MetricFilterCards } from './MetricFilters';

const problem = (error: unknown) => error instanceof Error ? error.message : 'History request failed. Please retry.';
const label = (text: string) => text.split('_').map(word => word.charAt(0).toUpperCase() + word.slice(1)).join(' ');
const statuses = ['draft', 'approved', 'rejected', 'no_mapping'];
const dateText = (value: string | null) => value ? new Date(value.endsWith('Z') ? value : value + 'Z').toLocaleString() : 'Not recorded';
const valueText = (value: unknown) => value === null || value === undefined ? 'No value' : typeof value === 'object' ? JSON.stringify(value) : String(value);
const fieldLabel: Record<string, string> = { standardized_col_id: 'Standard column', lob_target_id: 'LOB target', catalogue_version_id: 'Catalogue version', revision_number: 'Revision', reviewed_at: 'Reviewed at', tier_used: 'Tier used', reasoning_summary: 'Reasoning', source_header_id: 'Source header' };

function EventTimeline({ events, versions }: { events: AuditEvent[]; versions: Version[] }) {
  const display = (key: string, value: unknown) => key === 'catalogue_version_id' && value ? `Version ${versions.find(item => item.catalogue_version_id === value)?.version_number ?? value}` : valueText(value);
  return <ol className="history-timeline">{events.map(event => <li key={event.audit_event_id}>
    <div className="d-flex justify-content-between gap-3 flex-wrap"><h3 className="fs-6">{label(event.event_type)}</h3><span>{dateText(event.created_at)}</span></div>
    <p className="small">Actor: {event.actor_id || event.actor_type} · {event.actor_type}</p>
    {event.event_type === 'mapping_baseline' && <p className="alert alert-info">Baseline recorded when Phase 5 audit tracking began. Earlier changes are not known. This is not an original creation event.</p>}
    {event.metadata?.bulk_operation && <p className="history-operation">Grouped operation · {event.metadata.selected_count} submitted mappings · <code>{event.operation_id}</code></p>}
    <div className="table-responsive"><table className="table table-sm history-diff"><thead><tr><th>Field</th><th>Before</th><th>After</th></tr></thead><tbody>{auditDiff(event.before_state, event.after_state).map(change => <tr key={change.key}><th scope="row">{fieldLabel[change.key] ?? label(change.key)}</th><td>{display(change.key, change.before)}</td><td>{display(change.key, change.after)}</td></tr>)}</tbody></table></div>
  </li>)}</ol>;
}

export default function MappingHistory() {
  const [filters, setFilters] = useState<HistoryFilters>(emptyHistoryFilters);
  const [page, setPage] = useState(1); const [pageSize, setPageSize] = useState(50);
  const [data, setData] = useState<HistoryPage | null>(null); const [loading, setLoading] = useState(true);
  const [error, setError] = useState(''); const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState(''); const [detail, setDetail] = useState<HistoryRecord | null>(null);
  const [detailLoading, setDetailLoading] = useState(false); const [detailError, setDetailError] = useState('');
  const [events, setEvents] = useState<EventPage | null>(null); const [eventPage, setEventPage] = useState(1);
  const [timelineLoading, setTimelineLoading] = useState(false); const [timelineError, setTimelineError] = useState('');
  const [versions, setVersions] = useState<Version[]>([]); const [exporting, setExporting] = useState(false); const [notice, setNotice] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    catalogueRequest<Version[]>('catalogue/versions', { signal: controller.signal }).then(setVersions).catch(() => {});
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const controller = new AbortController(); setLoading(true); setError('');
    const timer = window.setTimeout(() => getHistory(filters, page, pageSize, controller.signal).then(result => {
      if (!controller.signal.aborted) setData(result);
    }).catch(error => { if (!controller.signal.aborted) setError(problem(error)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); }), 180);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [filters, page, pageSize, attempt]);
  useEffect(() => {
    if (!selected) { setDetail(null); return; }
    const controller = new AbortController(); setDetailLoading(true); setDetailError(''); setDetail(null);
    getHistoryDetail(selected, controller.signal).then(value => { if (!controller.signal.aborted) setDetail(value); })
      .catch(error => { if (!controller.signal.aborted) setDetailError(problem(error)); })
      .finally(() => { if (!controller.signal.aborted) setDetailLoading(false); });
    return () => controller.abort();
  }, [selected, attempt]);
  useEffect(() => {
    if (!selected) { setEvents(null); return; }
    const controller = new AbortController(); setTimelineLoading(true); setTimelineError('');
    getHistoryEvents(selected, eventPage, controller.signal).then(value => { if (!controller.signal.aborted) setEvents(value); })
      .catch(error => { if (!controller.signal.aborted) setTimelineError(problem(error)); })
      .finally(() => { if (!controller.signal.aborted) setTimelineLoading(false); });
    return () => controller.abort();
  }, [selected, eventPage, attempt]);

  function filter(key: keyof HistoryFilters, value: string) { setFilters(previous => ({ ...previous, [key]: value })); setPage(1); setSelected(''); }
  async function exportFiltered(format: 'csv' | 'json') {
    setExporting(true); setError(''); setNotice('');
    try { await downloadHistory(filters, format); setNotice('Exported the audit events for mappings matching these filters. Roster samples are excluded.'); }
    catch (error) { setError(problem(error)); } finally { setExporting(false); }
  }
  const counts = data?.status_counts;
  const options = [
    { value: '', label: 'All decisions', count: counts ? Object.values(counts).reduce((sum, value) => sum + value, 0) : null },
    ...statuses.map(value => ({ value, label: label(value), count: counts ? counts[value] ?? 0 : null })),
  ];
  return <>
    <div className="eyebrow">HUMAN REVIEW AND GOVERNANCE</div><h1>Mapping History</h1><p className="page-intro">Inspect saved decisions and their revision timelines, including superseded extractions.</p>
    <p className="catalogue-notice">Before Phase 5, only baseline/current state is guaranteed. Audit history is authoritative from Phase 5 onward. History is read-only.</p>
    <MetricFilterCards label="Decision history filters" options={options} value={filters.status} onChange={value => filter('status', value)} />
    <section className="note-card history-filters mb-4" aria-label="History filters">
      <label>Search by Roster ID<input type="search" className="form-control" maxLength={80} value={filters.roster_id ?? ''} onChange={event => filter('roster_id', event.target.value)} /></label>
      {([['raw_header', 'Raw header search'], ['filename', 'Filename filter'], ['sheet', 'Sheet filter'], ['canonical_id', 'Standard Column ID filter'], ['lob_target_id', 'LOB target ID filter']] as const).map(([key, text]) => <label key={key}>{text}<input className="form-control" value={filters[key]} onChange={event => filter(key, event.target.value)} /></label>)}
      <label>Status filter<select className="form-select" value={filters.status} onChange={event => filter('status', event.target.value)}><option value="">All statuses</option>{statuses.map(status => <option key={status} value={status}>{label(status)}</option>)}</select></label>
      <label>Catalogue version filter<select className="form-select" value={filters.catalogue_version_id} onChange={event => filter('catalogue_version_id', event.target.value)}><option value="">All versions</option>{versions.map(version => <option key={version.catalogue_version_id} value={version.catalogue_version_id}>Version {version.version_number}</option>)}</select></label>
      <label>Updated from<input className="form-control" type="date" value={filters.start_date} onChange={event => filter('start_date', event.target.value)} /></label><label>Updated through<input className="form-control" type="date" value={filters.end_date} onChange={event => filter('end_date', event.target.value)} /></label>
      <label><input type="checkbox" checked={filters.include_archived === 'true'} onChange={event => filter('include_archived', event.target.checked ? 'true' : '')} /> Include archived demo history</label><button className="btn btn-outline-secondary" onClick={() => { setFilters(emptyHistoryFilters()); setPage(1); setSelected(''); }}>Clear history filters</button>
    </section>
    {error && <div className="alert alert-danger" role="alert">{error}<button className="btn btn-outline-danger ms-3" onClick={() => setAttempt(value => value + 1)}>Retry history</button></div>}
    {notice && <p className="alert alert-info" role="status">{notice}</p>}
    <div className="mapping-toolbar"><p>Newest activity first · {data?.total ?? 0} matching decisions</p><div className="d-flex gap-2">{(['csv', 'json'] as const).map(format => <button key={format} className="btn btn-outline-primary" disabled={exporting || loading} onClick={() => void exportFiltered(format)}>Export history {format.toUpperCase()}</button>)}</div></div>
    {exporting && <p role="status">Exporting history…</p>}{loading && <p role="status">Loading mapping history…</p>}
    {!loading && data && <><section className="catalogue-panel" aria-label="Mapping history records"><div className="table-responsive"><table className="table history-table"><thead><tr>{['File / Sheet', 'Raw Column', 'Standard Column', 'LOB Target', 'Status', 'Revision', 'Catalogue Version', 'Updated At', 'Reviewed At', 'Actions'].map(text => <th key={text}>{text}</th>)}</tr></thead><tbody>{data.items.map(record => <tr key={record.mapping_decision_id}><td>{record.original_filename}<small className="d-block">{record.sheet_name} · extraction {record.extraction_revision}</small>{!record.source_header_active && <span className="badge text-bg-secondary">Superseded source header</span>}</td><td>{record.raw_header || `[Blank column ${record.column_letter}]`}</td><td>{record.standardized_col_name || record.standardized_col_id || 'Unselected'}</td><td>{record.lob_target_name || record.lob_target_id || 'None'}</td><td>{label(record.status)}</td><td>{record.revision_number}</td><td>{record.catalogue_version_number ? `Version ${record.catalogue_version_number}` : record.catalogue_version_id || 'Unavailable'}</td><td>{dateText(record.updated_at)}</td><td>{dateText(record.reviewed_at)}</td><td><button className="btn btn-sm btn-outline-primary" aria-label={`View history ${record.mapping_decision_id}`} onClick={() => { setSelected(record.mapping_decision_id); setEventPage(1); }}>View timeline</button></td></tr>)}</tbody></table></div>{!data.items.length && <div className="p-4"><h2>No mapping sessions yet</h2><p>No saved decisions match these filters. Save a mapping in the workspace or adjust the filters.</p></div>}</section>
      <div className="history-pagination"><button className="btn btn-outline-primary" disabled={page <= 1} onClick={() => setPage(value => value - 1)}>Previous history page</button><span>Page {page} of {Math.max(1, Math.ceil(data.total / pageSize))}</span><button className="btn btn-outline-primary" disabled={page * pageSize >= data.total} onClick={() => setPage(value => value + 1)}>Next history page</button><label>History page size<select className="form-select" value={pageSize} onChange={event => { setPageSize(Number(event.target.value)); setPage(1); }}>{[10, 25, 50, 100, 200].map(size => <option key={size}>{size}</option>)}</select></label></div>
    </>}
    {selected && <section className="note-card mt-4" aria-label="Mapping history details"><div className="d-flex justify-content-between"><h2>Decision and revision timeline</h2><button className="btn btn-outline-secondary" onClick={() => setSelected('')}>Close history details</button></div>
      {detailLoading && <p role="status">Loading decision details…</p>}{detailError && <p className="alert alert-danger" role="alert">{detailError}</p>}
      {detail && <><dl className="runtime-grid"><dt>Raw Header</dt><dd>{detail.raw_header || '[Blank]'}</dd><dt>Standard Column</dt><dd>{detail.standardized_col_name || detail.standardized_col_id || 'None'}</dd><dt>LOB Target</dt><dd>{detail.lob_target_name || 'None'}</dd><dt>Status</dt><dd>{label(detail.status)}</dd><dt>Revision</dt><dd>{detail.revision_number}</dd><dt>Catalogue Version</dt><dd>Version {detail.catalogue_version_number ?? detail.catalogue_version_id}</dd><dt>Tier Used</dt><dd>{detail.tier_used}</dd><dt>Confidence</dt><dd>{detail.confidence ?? 'Not applicable'}</dd><dt>Reviewed At</dt><dd>{dateText(detail.reviewed_at)}</dd><dt>Source Extraction</dt><dd>{detail.extraction_revision} · {detail.source_header_active ? 'Current' : 'Superseded'}</dd></dl><a className="btn btn-outline-primary mb-4" href={workspaceLink(detail.source_header_active ? 'mapping' : 'headers', detail.source_file_id, detail.source_sheet_id, detail.source_header_active ? detail.extraction_revision : undefined)}>Open current roster in workspace</a></>}
      <h3 className="fs-5">Revision timeline · oldest first</h3>{timelineLoading && <p role="status">Loading revision timeline…</p>}{timelineError && <p className="alert alert-danger" role="alert">{timelineError}</p>}
      {events && !timelineLoading && <><EventTimeline events={events.items} versions={versions} /><div className="history-pagination"><button className="btn btn-sm btn-outline-primary" disabled={eventPage === 1} onClick={() => setEventPage(value => value - 1)}>Earlier events</button><span>Event page {eventPage}</span><button className="btn btn-sm btn-outline-primary" disabled={eventPage * 50 >= events.total} onClick={() => setEventPage(value => value + 1)}>Later events</button></div></>}
      {(detailError || timelineError) && <button className="btn btn-outline-primary" onClick={() => setAttempt(value => value + 1)}>Retry history details</button>}
    </section>}
  </>;
}
