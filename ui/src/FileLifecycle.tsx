import { useEffect, useRef, useState } from 'react';
import { listSheetCards } from './sheetWorkflowApi';
import type { SheetCard } from './sheetWorkflowApi';
import { workspaceLink } from './workspaceRoutes';
import { sourceLabel } from './BulkMappingReview';
import MetricFilters from './MetricFilters';
import SheetSearch, { initialSheetSearch, matchesSheetName, RosterIdFilterCard } from './SheetSearch';
import type { SheetSearchValue } from './SheetSearch';
import { HeaderDate, MappingSheetDates } from './SheetDates';
import RosterCardHeading from './RosterCardHeading';

const metricsOptions = [
  { value: 'all', label: 'Sheets on this page' },
  { value: 'saved', label: 'Headers saved' },
  { value: 'awaiting_approval', label: 'Mappings awaiting approval' },
  { value: 'approved', label: 'Mappings approved' },
  { value: 'attention', label: 'Needs attention' },
];

function matchesStage(card: SheetCard, stage: string) {
  switch (stage) {
    case 'all': return true;
    case 'saved': return card.header_status === 'headers_saved';
    case 'awaiting_approval': return card.mapping?.status === 'draft';
    case 'approved': return card.mapping?.status === 'approved';
    case 'attention': return card.header_status === 'rejected' || card.mapping?.status === 'failed' || !!card.mapping?.metrics?.unresolved;
    default: return false;
  }
}

export default function FileLifecycle() {
  const [cards, setCards] = useState<SheetCard[]>([]);
  const [search, setSearch] = useState(initialSheetSearch); const [filter, setFilter] = useState('all');
  const [offset, setOffset] = useState(0); const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(true); const [error, setError] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [metrics, setMetrics] = useState('');
  const refreshCards = useRef<() => void>(() => {});
  const rosterId = search.field === 'roster_id' ? search.query.trim() : '';
  const exact = search.field === 'roster_id' && !!search.exact;
  function changeSearch(value: SheetSearchValue) { setSearch(value); setOffset(0); }
  useEffect(() => {
    const controller = new AbortController();
    let inFlight = false;
    setCards([]); setMore(false); setLoaded(false); setError('');
    async function refresh() {
      if (inFlight || controller.signal.aborted) return;
      inFlight = true;
      setBusy(true);
      try {
        const result = await listSheetCards(undefined, offset, controller.signal, rosterId, exact);
        if (!controller.signal.aborted) {
          setCards(result.cards); setMore(result.has_more); setLoaded(true); setError('');
        }
      } catch {
        if (!controller.signal.aborted) setError('Could not refresh file progress. It will retry automatically, or you can use Refresh status.');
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
  }, [offset, rosterId, exact]);
  const matchingSearch = cards.filter(card => matchesSheetName(search, `${card.display_filename} ${card.parent_filename} ${card.sheet_name}`));
  const visible = matchingSearch.filter(card => matchesStage(card, filter));
  return <>
    <h1>File Lifecycle</h1>
    <p className="page-intro">See what’s done and what to do next, from reviewing column headings to approving the mapping. If a file has several sheets, each sheet has its own status.</p>
    <MetricFilters label="File progress filters" items={matchingSearch} options={metricsOptions} value={filter} onChange={setFilter} matches={matchesStage}
      leadingFilter={<RosterIdFilterCard value={search} onChange={changeSearch} view="lifecycle" />} />
    <div className="mapping-filters my-4"><SheetSearch value={search} onChange={changeSearch} /></div>
    <div className="workspace-actions mb-3"><button className="btn btn-outline-primary" disabled={busy} onClick={() => refreshCards.current()}>Refresh status</button></div>
    {busy && !loaded && <p role="status">Loading processing status…</p>}
    {error && <p role="alert" className="alert alert-warning">{loaded && 'Showing the last loaded status. '}{error}</p>}
    <div className="roster-cards">{visible.map(card => <article className="roster-card" key={card.source_sheet_id} aria-label={`Processing sheet ${card.sheet_name}`}>
      <RosterCardHeading filename={card.display_filename} rosterId={card.roster_id} />
      <p className="small">Sheet: {card.sheet_name} · Parent workbook: {card.parent_filename}</p>
      <div className="mb-3"><HeaderDate card={card} />{card.mapping && <MappingSheetDates mapping={card.mapping} />}</div>
      <ol className="phase-milestones" aria-label="Processing milestones">
        <li className={card.header_status === 'headers_saved' ? 'milestone-done' : card.header_status === 'rejected' ? 'milestone-error' : 'milestone-pending'}><strong>{card.header_status === 'headers_saved' ? '✓ Headers Saved' : card.header_status === 'rejected' ? '✕ Sheet Rejected' : '◷ Headers Pending'}</strong><span>H{card.revision} · {card.header_count} headers{card.header_reuse ? ' · Reused confirmation' : ''}</span></li>
        <li className={card.mapping?.status === 'approved' ? 'milestone-done' : card.mapping?.status === 'failed' ? 'milestone-error' : 'milestone-pending'}><strong>{card.mapping?.status === 'approved' ? card.mapping.approval_mode === 'automatic_tier_0' ? '✓ Auto-approved (Tier 0)' : '✓ Mapping Approved' : card.mapping ? `◷ ${card.mapping.status === 'draft' ? 'Mapping Ready for Review' : card.mapping.status === 'failed' ? 'Mapping Needs Attention' : `Mapping ${card.mapping.status}`}` : card.mapping_enabled ? '◷ Ready for Mapping' : '○ Mapping Locked'}</strong><span>{card.mapping?.metrics ? `${card.mapping.metrics.processed}/${card.mapping.metrics.total} processed · ${card.mapping.metrics.unresolved} unresolved` : card.mapping_enabled ? 'You can start mapping this sheet.' : 'Save the column headings to unlock mapping.'}</span></li>
        <li className={card.mapping?.status === 'approved' ? 'milestone-done' : 'milestone-pending'}><strong>{card.mapping?.status === 'approved' ? '✓ Approved Metrics / Exports' : card.mapping && !['queued', 'running'].includes(card.mapping.status) ? '◷ Draft Metrics Ready' : '○ Metrics Pending'}</strong><span>{card.mapping?.status === 'approved' ? 'Available in Past Mappings' : 'Final exports require approval'}</span></li>
      </ol>
      <div className="workspace-actions">{card.header_status !== 'headers_saved' && <a className="btn btn-outline-primary" href={workspaceLink('headers', card.source_file_id, card.source_sheet_id)}>{card.header_status === 'rejected' ? 'View Rejected Sheet' : 'Review Sheet Headers'}</a>}
        {card.mapping_enabled && <a className="btn btn-primary" href={`${workspaceLink('mapping', card.source_file_id, card.source_sheet_id, card.revision)}${card.mapping ? `&run=${card.mapping.run_id}` : ''}`}>{card.mapping?.status === 'approved' ? 'View Mapping' : card.mapping ? 'Continue Mapping' : 'Start Mapping'}</a>}
        {card.mapping?.metrics && <button className="btn btn-outline-primary" onClick={() => setMetrics(metrics === card.source_sheet_id ? '' : card.source_sheet_id)}>View Stage Metrics</button>}
      </div>
      {metrics === card.source_sheet_id && card.mapping?.metrics && <section className="note-card mt-3" aria-label="Stage metrics"><h3>{card.mapping.status === 'approved' ? 'Approved' : 'Draft'} resolution summary</h3><div className="resolution-bars">{Object.entries(card.mapping.metrics.final_sources).map(([source, count]) => <div key={source}><span>{sourceLabel(source)}: {count}</span><meter min={0} max={Math.max(1, card.mapping!.metrics!.total)} value={count} aria-label={`${sourceLabel(source)} count`} /></div>)}</div></section>}
    </article>)}</div>
    {loaded && !visible.length && <p className="note-card">No matching sheets on this page.</p>}
    <div className="workspace-actions"><button className="btn btn-outline-primary" disabled={busy || !offset} onClick={() => setOffset(n => Math.max(0, n - 50))}>Previous files</button><span>Page {offset / 50 + 1}</span><button className="btn btn-outline-primary" disabled={busy || !more} onClick={() => setOffset(n => n + 50)}>More files</button></div>
  </>;
}
