import { useEffect, useRef, useState } from 'react';
import { listRosterCounts } from './sheetWorkflowApi';
import type { RosterCount, RosterCountView } from './sheetWorkflowApi';

export type SheetSearchValue = { field: 'roster_id' | 'file'; query: string; exact?: boolean };
export const initialSheetSearch: SheetSearchValue = { field: 'roster_id', query: '' };

export function matchesSheetName(search: SheetSearchValue, names: string) {
  return search.field === 'roster_id' || names.toLowerCase().includes(search.query.trim().toLowerCase());
}

type SearchProps = { value: SheetSearchValue; onChange: (value: SheetSearchValue) => void };

export function RosterIdFilterCard({ value, onChange, view, schema, refreshKey }: SearchProps & {
  view: RosterCountView; schema?: string; refreshKey?: number;
}) {
  const [counts, setCounts] = useState<RosterCount[] | null>(null);
  const [error, setError] = useState(false);
  const picker = useRef<HTMLDetailsElement>(null);
  const summary = useRef<HTMLElement>(null);
  const selected = value.field === 'roster_id' && value.exact ? value.query : '';

  useEffect(() => {
    const controller = new AbortController();
    async function refresh() {
      try {
        const result = await listRosterCounts(view, schema, controller.signal);
        if (!Array.isArray(result)) throw new Error('Invalid roster counts response.');
        if (!controller.signal.aborted) { setCounts(result); setError(false); }
      } catch { if (!controller.signal.aborted) setError(true); }
    }
    setCounts(null);
    setError(false);
    void refresh();
    window.addEventListener('focus', refresh);
    const timer = view === 'lifecycle' ? window.setInterval(() => {
      if (document.visibilityState === 'visible') void refresh();
    }, 10000) : undefined;
    return () => { controller.abort(); window.removeEventListener('focus', refresh); window.clearInterval(timer); };
  }, [view, schema, refreshKey]);

  function choose(rosterId: string) {
    onChange({ field: 'roster_id', query: rosterId, exact: !!rosterId });
    if (picker.current) picker.current.open = false;
    summary.current?.focus();
  }

  return <details ref={picker} className="roster-filter-picker" onKeyDown={event => {
    if (event.key === 'Escape' && picker.current?.open) {
      picker.current.open = false;
      summary.current?.focus();
    }
  }}>
    <summary ref={summary} className="note-card metric-filter roster-filter-card" data-active={!!selected}>
      <strong>{counts?.length ?? '—'}</strong>
      <span>Roster IDs</span>
      {selected && <span className="fw-semibold">Selected {selected}</span>}
    </summary>
    <div className="note-card roster-filter-options" role="group" aria-label="Choose a Roster ID">
      <button className="btn btn-outline-primary btn-sm text-start" type="button" aria-pressed={!value.query} onClick={() => choose('')}>All rosters</button>
      {error && <p className="small mb-0" role="status">Could not load roster counts.</p>}
      {!error && counts === null && <p className="small mb-0" role="status">Loading rosters…</p>}
      {counts?.length === 0 && <p className="small mb-0">No roster IDs in this view.</p>}
      {counts?.map(item => <button className="btn btn-outline-primary btn-sm text-start d-flex justify-content-between gap-2" key={item.roster_id} type="button"
        aria-pressed={selected === item.roster_id} onClick={() => choose(item.roster_id)}>
        <span>{item.roster_id}</span><span>{item.count} {view === 'mapping-history' ? 'revisions' : 'sheets'}</span>
      </button>)}
    </div>
  </details>;
}

export default function SheetSearch({ value, onChange }: SearchProps) {
  return <>
    <label>Search by<select className="form-select" value={value.field} onChange={event => onChange({ field: event.target.value === 'file' ? 'file' : 'roster_id', query: '' })}>
      <option value="roster_id">Roster ID</option>
      <option value="file">File or sheet name</option>
    </select></label>
    <label>{value.field === 'roster_id' ? 'Search by Roster ID' : 'Search this page by file or sheet name'}<input type="search" className="form-control" value={value.query} maxLength={value.field === 'roster_id' ? 80 : undefined} onChange={event => onChange({ field: value.field, query: event.target.value })} /></label>
  </>;
}
