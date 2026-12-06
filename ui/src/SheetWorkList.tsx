import { useEffect, useState } from 'react';
import { downloadUrl, listSheetCards, workflowPath } from './sheetWorkflowApi';
import type { SheetCard } from './sheetWorkflowApi';
import { workspaceLink } from './workspaceRoutes';
import MetricFilters from './MetricFilters';
import SheetSearch, { initialSheetSearch, matchesSheetName, RosterIdFilterCard } from './SheetSearch';
import type { SheetSearchValue } from './SheetSearch';
import { HeaderDate, MappingSheetDates } from './SheetDates';
import RosterCardHeading from './RosterCardHeading';

type Mode = 'headers' | 'mapping' | 'header-history';
const pageSize = 50;
const lists = {
  headers: {
    title: 'Review Headers', intro: 'Choose a sheet and confirm the row that contains its column names.',
    empty: 'No sheets on this page need header review.', next: 'Go to Process a File', href: '#workspace',
    show: (card: SheetCard) => card.header_status === 'pending' || card.header_status === 'extracted_unconfirmed',
    options: [{ value: 'pending', label: 'Ready to review' }, { value: 'extracted_unconfirmed', label: 'Waiting for confirmation' }],
  },
  mapping: {
    title: 'Map Columns', intro: 'Start or continue mapping a sheet after its headers have been saved.',
    empty: 'No sheets on this page are waiting for mapping.', next: 'Go to Review Headers', href: '#headers',
    show: (card: SheetCard) => card.mapping_enabled && card.mapping?.status !== 'approved',
    options: [{ value: 'ready', label: 'Ready to map' }, { value: 'in_progress', label: 'In progress' }, { value: 'draft', label: 'Drafts to review' }, { value: 'failed', label: 'Needs attention' }],
  },
  'header-history': {
    title: 'Header History', intro: 'Find saved header rows and rejected sheets. Download the confirmed headers for your records.',
    empty: 'No saved headers or rejected sheets on this page.', next: 'Go to Review Headers', href: '#headers',
    show: (card: SheetCard) => card.header_status === 'headers_saved' || card.header_status === 'rejected',
    options: [{ value: 'headers_saved', label: 'Headers saved' }, { value: 'rejected', label: 'Sheets rejected' }],
  },
};

const headerLabels = {
  pending: 'Ready to review', extracted_unconfirmed: 'Waiting for confirmation',
  headers_saved: 'Headers saved', rejected: 'Sheet rejected',
};
const mappingLabels: Record<string, string> = {
  queued: 'Waiting to start', running: 'Mapping in progress', draft: 'Draft ready for review', failed: 'Mapping needs attention',
};

export default function SheetWorkList({ mode }: { mode: Mode }) {
  const list = lists[mode];
  const [cards, setCards] = useState<SheetCard[]>([]);
  const [offset, setOffset] = useState(0);
  const [more, setMore] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [search, setSearch] = useState(initialSheetSearch);
  const [status, setStatus] = useState('all');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const schema = mode === 'header-history' ? new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('output') ?? undefined : undefined;
  const rosterId = search.field === 'roster_id' ? search.query.trim() : '';
  const exact = search.field === 'roster_id' && !!search.exact;
  function changeSearch(value: SheetSearchValue) { setSearch(value); setOffset(0); }

  useEffect(() => {
    const controller = new AbortController();
    setError('');
    setLoading(true);
    listSheetCards(schema, offset, controller.signal, rosterId, exact).then(result => {
      if (!controller.signal.aborted) { setCards(result.cards); setMore(result.has_more); }
    }).catch(problem => {
      if (!controller.signal.aborted) setError(problem instanceof Error ? problem.message : 'Could not load sheets.');
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [schema, offset, attempt, rosterId, exact]);

  const matchingSearch = cards.filter(list.show).filter(card =>
    matchesSheetName(search, `${card.display_filename} ${card.parent_filename} ${card.sheet_name}`));
  const options = [{ value: 'all', label: 'All sheets on this page' }, ...list.options];
  function matchesStatus(card: SheetCard, value: string) {
    if (value === 'all') return true;
    if (mode !== 'mapping') return card.header_status === value;
    const current = card.mapping?.status ?? 'ready';
    return value === 'in_progress' ? current === 'queued' || current === 'running' : current === value;
  }
  const visible = matchingSearch.filter(card => matchesStatus(card, status));

  return <>
    <h1>{list.title}</h1><p className="page-intro">{list.intro}</p>
    <MetricFilters label={`${list.title} filters`} items={matchingSearch} options={options} value={status} onChange={setStatus} matches={matchesStatus}
      leadingFilter={<RosterIdFilterCard value={search} onChange={changeSearch} view={mode} schema={schema} refreshKey={attempt} />} />
    <div className="mapping-filters mb-3">
      <SheetSearch value={search} onChange={changeSearch} />
      {mode !== 'headers' && <label>{mode === 'mapping' ? 'Mapping status' : 'Header status'}<select className="form-select" value={status} onChange={event => setStatus(event.target.value)}>
        {options.map(option => <option key={option.value} value={option.value}>{option.value === 'all' ? 'All statuses' : option.label}</option>)}
      </select></label>}
    </div>
    <div className="workspace-actions mb-3"><button className="btn btn-outline-primary" disabled={loading} onClick={() => setAttempt(value => value + 1)}>Refresh sheets</button></div>
    {loading && <p role="status">Loading sheets…</p>}
    {error && <p role="alert" className="alert alert-danger">{error}</p>}
    {!loading && !error && !visible.length && <section className="note-card mb-3">
      <p>{search.query.trim() || status !== 'all' ? 'No sheets on this page match your filters.' : list.empty}</p>
      <a className="btn btn-outline-primary mt-2" href={list.href}>{list.next}</a>
    </section>}
    {!loading && !error && <div className="roster-cards">{visible.map(card => {
      const headerSaved = card.header_status === 'headers_saved';
      const rejected = card.header_status === 'rejected';
      const mapping = card.mapping;
      const mappingUrl = workspaceLink('mapping', card.source_file_id, card.source_sheet_id, card.revision);
      return <article className="roster-card" key={card.source_sheet_id} aria-label={`Sheet ${card.sheet_name}`}>
        <RosterCardHeading filename={card.display_filename} rosterId={card.roster_id} />
        <span className={`extraction-status extraction-${rejected ? 'rejected' : headerSaved && mode !== 'mapping' ? 'extracted' : 'pending'}`}>
          {mode === 'mapping' ? (mappingLabels[mapping?.status ?? ''] ?? 'Ready to map') : headerLabels[card.header_status]}
        </span>
        <p className="small">Sheet <strong>{card.sheet_name}</strong>{card.parent_filename !== card.display_filename && <> · From {card.parent_filename}</>}</p>
        <div className="mb-3">{mode === 'mapping' && mapping ? <MappingSheetDates mapping={mapping} /> : <HeaderDate card={card} />}</div>
        {mode === 'header-history' && headerSaved && <p>{card.header_count} headers · {card.header_row === null ? 'Header row unavailable' : `Row ${card.header_row + 1}`} · Revision H{card.revision}</p>}
        {mode === 'header-history' && card.header_reuse && <p className="text-success">Confirmed headers reused from an identical file.</p>}
        {mode === 'header-history' && card.rejection_reason && <p>Reason for rejection: {card.rejection_reason}</p>}
        {mode === 'mapping' && mapping?.metrics && <p>{mapping.metrics.processed} of {mapping.metrics.total} columns processed · {mapping.metrics.unresolved} still to review</p>}
        <div className="workspace-actions">
          {mode === 'mapping'
            ? <a className="btn btn-primary" href={mapping ? `${mappingUrl}&run=${mapping.run_id}` : mappingUrl}>{mapping ? 'Continue Mapping' : 'Start Mapping'}</a>
            : <a className="btn btn-primary" href={workspaceLink('headers', card.source_file_id, card.source_sheet_id)}>{mode === 'headers' ? 'Review Sheet Headers' : rejected ? 'View Rejected Sheet' : 'View Saved Headers'}</a>}
          {mode === 'header-history' && headerSaved && (['xlsx', 'json'] as const).map(format => <a key={format} className="btn btn-outline-primary" href={downloadUrl(`${workflowPath(card.source_file_id, card.source_sheet_id)}/headers-export?revision=${card.revision}&format=${format}`)} download>Headers {format === 'xlsx' ? 'Excel' : 'JSON'}</a>)}
        </div>
      </article>;
    })}</div>}
    {(offset > 0 || more) && <div className="workspace-actions mt-3">
      <button className="btn btn-outline-primary" disabled={loading || !offset} onClick={() => setOffset(value => Math.max(0, value - pageSize))}>Previous files</button>
      <span>Page {offset / pageSize + 1}</span>
      <button className="btn btn-outline-primary" disabled={loading || !more} onClick={() => setOffset(value => value + pageSize)}>More files</button>
    </div>}
  </>;
}
