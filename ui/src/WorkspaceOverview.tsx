import { useEffect, useRef, useState } from 'react';
import { listSheetCards } from './sheetWorkflowApi';
import type { SheetCard } from './sheetWorkflowApi';
import { listOutputSchemas } from './outputSchemaApi';
import type { OutputSchema } from './outputSchemaApi';
import { workspaceLink } from './workspaceRoutes';
import { sourceLabel } from './BulkMappingReview';

export default function WorkspaceOverview() {
  const [cards, setCards] = useState<SheetCard[]>([]);
  const [schemas, setSchemas] = useState<OutputSchema[]>([]);
  const [output, setOutput] = useState('all');
  const [search, setSearch] = useState(''); const [filter, setFilter] = useState('all');
  const [offset, setOffset] = useState(0); const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(true); const [error, setError] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [metrics, setMetrics] = useState('');
  const refreshCards = useRef<() => void>(() => {});
  useEffect(() => { void listOutputSchemas().then(setSchemas).catch(() => {}); }, []);
  useEffect(() => {
    const controller = new AbortController();
    let inFlight = false;
    setCards([]); setMore(false); setLoaded(false); setError('');
    async function refresh() {
      if (inFlight || controller.signal.aborted) return;
      inFlight = true;
      setBusy(true);
      try {
        const result = await listSheetCards(output === 'all' ? undefined : output, offset, controller.signal);
        if (!controller.signal.aborted) {
          setCards(result.cards); setMore(result.has_more); setLoaded(true); setError('');
        }
      } catch {
        if (!controller.signal.aborted) setError('Could not refresh Mapping Workspace. It will retry automatically, or you can use Refresh status.');
      } finally {
        inFlight = false;
        if (!controller.signal.aborted) setBusy(false);
      }
    }
    refreshCards.current = refresh;
    void refresh();
    const timer = window.setInterval(() => { if (document.visibilityState === 'visible') refresh(); }, 10000);
    window.addEventListener('focus', refresh);
    return () => { controller.abort(); window.clearInterval(timer); window.removeEventListener('focus', refresh); };
  }, [output, offset]);
  const counts = {
    'Sheets on this page': cards.length,
    'Headers saved': cards.filter(c => c.header_status === 'headers_saved').length,
    'Mappings awaiting approval': cards.filter(c => c.mapping && c.mapping.status !== 'approved').length,
    'Mappings approved': cards.filter(c => c.mapping?.status === 'approved').length,
  };
  const visible = cards.filter(c => `${c.display_filename} ${c.sheet_name}`.toLowerCase().includes(search.toLowerCase()) && (filter === 'all'
    || filter === 'headers' && c.header_status !== 'headers_saved'
    || filter === 'mapping' && c.mapping_enabled && c.mapping?.status !== 'approved'
    || filter === 'approved' && c.mapping?.status === 'approved'
    || filter === 'attention' && (c.header_status === 'rejected' || c.mapping?.status === 'failed' || !!c.mapping?.metrics?.unresolved)));
  return <>
    <div className="eyebrow">PROCESSING OVERVIEW</div><h1>Mapping Workspace</h1>
    <p className="page-intro">Track each sheet from confirmed headers to approved mappings. Phase editors and exports live in their own history pages.</p>
    <div className="overview-summary" aria-label="Processing summary">{Object.entries(counts).map(([label, value]) => <section className="note-card" key={label}><strong>{value}</strong><span>{label}</span></section>)}</div>
    <div className="mapping-filters my-4"><label>Search processing status<input className="form-control" value={search} onChange={e => setSearch(e.target.value)} /></label>
      <label>LOB Output filter<select className="form-select" value={output} onChange={e => { setOutput(e.target.value); setOffset(0); }}><option value="all">All outputs</option><option value="">Legacy catalogue</option>{schemas.map(s => <option key={s.output_schema_id} value={s.output_schema_id}>{s.schema_name}</option>)}</select></label>
      <label>Processing stage<select className="form-select" value={filter} onChange={e => setFilter(e.target.value)}><option value="all">All stages</option><option value="headers">Headers pending</option><option value="mapping">Mapping pending</option><option value="approved">Approved</option><option value="attention">Needs attention</option></select></label>
    </div>
    <div className="workspace-actions mb-3"><a className="btn btn-primary" href="#header-history">Open Header Detection</a><a className="btn btn-outline-primary" href="#history">Open Mapping History</a><button className="btn btn-outline-primary" disabled={busy} onClick={() => refreshCards.current()}>Refresh status</button></div>
    {busy && !loaded && <p role="status">Loading processing status…</p>}
    {error && <p role="alert" className="alert alert-warning">{loaded && 'Showing the last loaded status. '}{error}</p>}
    <div className="roster-cards">{visible.map(card => <article className="roster-card" key={card.source_sheet_id} aria-label={`Processing sheet ${card.sheet_name}`}>
      <h2>{card.display_filename}</h2><p className="small">Sheet: {card.sheet_name} · Parent workbook: {card.parent_filename}</p>
      <ol className="phase-milestones" aria-label="Processing milestones">
        <li className={card.header_status === 'headers_saved' ? 'milestone-done' : card.header_status === 'rejected' ? 'milestone-error' : 'milestone-pending'}><strong>{card.header_status === 'headers_saved' ? '✓ Headers Saved' : card.header_status === 'rejected' ? '✕ Sheet Rejected' : '◷ Headers Pending'}</strong><span>H{card.revision} · {card.header_count} headers{card.header_reuse ? ' · Reused confirmation' : ''}</span></li>
        <li className={card.mapping?.status === 'approved' ? 'milestone-done' : 'milestone-pending'}><strong>{card.mapping?.status === 'approved' ? card.mapping.approval_mode === 'automatic_tier_0' ? '✓ Auto-approved (Tier 0)' : '✓ Mapping Approved' : card.mapping ? `◷ ${card.mapping.status === 'draft' ? 'Mapping Ready for Review' : card.mapping.status === 'failed' ? 'Mapping Needs Attention' : `Mapping ${card.mapping.status}`}` : card.mapping_enabled ? '◷ Ready for Mapping' : '○ Mapping Locked'}</strong><span>{card.mapping?.metrics ? `${card.mapping.metrics.processed}/${card.mapping.metrics.total} processed · ${card.mapping.metrics.unresolved} unresolved` : 'Waiting for the previous stage'}</span></li>
        <li className={card.mapping?.status === 'approved' ? 'milestone-done' : 'milestone-pending'}><strong>{card.mapping?.status === 'approved' ? '✓ Approved Metrics / Exports' : card.mapping && !['queued', 'running'].includes(card.mapping.status) ? '◷ Draft Metrics Ready' : '○ Metrics Pending'}</strong><span>{card.mapping?.status === 'approved' ? 'Available in Mapping History' : 'Final exports require approval'}</span></li>
      </ol>
      <div className="workspace-actions">{card.header_status !== 'headers_saved' && <a className="btn btn-outline-primary" href={workspaceLink('headers', card.source_file_id, card.source_sheet_id)}>Continue Header Review</a>}
        {card.mapping_enabled && <a className="btn btn-primary" href={`${workspaceLink('mapping', card.source_file_id, card.source_sheet_id, card.revision)}${card.mapping ? `&run=${card.mapping.run_id}` : ''}`}>{card.mapping?.status === 'approved' ? 'View Mapping' : card.mapping ? 'Continue Mapping' : 'Start Mapping'}</a>}
        {card.mapping?.metrics && <button className="btn btn-outline-primary" onClick={() => setMetrics(metrics === card.source_sheet_id ? '' : card.source_sheet_id)}>View Stage Metrics</button>}
      </div>
      {metrics === card.source_sheet_id && card.mapping?.metrics && <section className="note-card mt-3" aria-label="Stage metrics"><h3>{card.mapping.status === 'approved' ? 'Approved' : 'Draft'} resolution summary</h3><div className="resolution-bars">{Object.entries(card.mapping.metrics.final_sources).map(([source, count]) => <div key={source}><span>{sourceLabel(source)}: {count}</span><meter min={0} max={Math.max(1, card.mapping!.metrics!.total)} value={count} aria-label={`${sourceLabel(source)} count`} /></div>)}</div></section>}
    </article>)}</div>
    {loaded && !visible.length && <p className="note-card">No matching sheets. Upload a workbook in Header Detection History to begin.</p>}
    <div className="workspace-actions"><button className="btn btn-outline-primary" disabled={busy || !offset} onClick={() => setOffset(n => Math.max(0, n - 50))}>Previous files</button><span>Page {offset / 50 + 1}</span><button className="btn btn-outline-primary" disabled={busy || !more} onClick={() => setOffset(n => n + 50)}>More files</button></div>
  </>;
}
