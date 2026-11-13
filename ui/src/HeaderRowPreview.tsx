import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { getPreview } from './ingestionApi';
import type { Preview } from './ingestionApi';

type Direction = 'first' | 'earlier' | 'later';
type WindowState = Pick<Preview, 'rows' | 'available_rows' | 'rows_truncated' | 'column_count'>;

// The existing API returns three rows before the requested row and five after it.
const firstCenter = 3;
const earlierCenter = (first: number) => Math.max(0, first - 6);
const laterCenter = (last: number, max: number) => Math.min(last + 4, max);

export default function HeaderRowPreview({ fileId, sheetId, sheetName, preview, startAtTop, headerRow, busy, select }: {
  fileId: string; sheetId: string; sheetName?: string; preview: Preview; startAtTop: boolean;
  headerRow: number | null; busy: boolean; select: (row: number) => void;
}) {
  const startsAtTop = startAtTop && (preview.rows[0]?.row_index ?? 0) > 0;
  const [windowState, setWindowState] = useState<WindowState>(() => startsAtTop ? { ...preview, rows: [] } : preview);
  const [loading, setLoading] = useState<Direction | null>(startsAtTop ? 'first' : null);
  const [failure, setFailure] = useState<{ direction: Direction; message: string } | null>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const request = useRef<AbortController | null>(null);
  const anchor = useRef<{ height: number; top: number } | null>(null);
  const scrollTop = useRef(0);
  const rows = windowState.rows;
  const first = rows[0]?.row_index ?? 0;
  const last = rows.at(-1)?.row_index ?? -1;
  const moreAbove = first > 0;
  const moreBelow = rows.length > 0 && last < preview.max_header_row
    && (windowState.rows_truncated || last + 1 < windowState.available_rows);
  const columnCount = Math.min(windowState.column_count, preview.preview_max_columns);

  async function load(direction: Direction, center: number) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setLoading(direction); setFailure(null);
    try {
      const next = await getPreview(fileId, sheetId, center, controller.signal);
      if (controller.signal.aborted) return;
      if (direction === 'earlier' && viewport.current) {
        anchor.current = { height: viewport.current.scrollHeight, top: viewport.current.scrollTop };
      }
      setWindowState(previous => {
        const byIndex = new Map(previous.rows.map(row => [row.row_index, row]));
        for (const row of next.rows) byIndex.set(row.row_index, row);
        return {
          rows: [...byIndex.values()].sort((a, b) => a.row_index - b.row_index),
          available_rows: Math.max(previous.available_rows, next.available_rows),
          rows_truncated: next.available_rows >= previous.available_rows ? next.rows_truncated : previous.rows_truncated,
          column_count: Math.max(previous.column_count, next.column_count),
        };
      });
    } catch (error) {
      if (!controller.signal.aborted) setFailure({
        direction, message: error instanceof Error ? error.message : 'Could not load more rows.',
      });
    } finally {
      if (request.current === controller) {
        request.current = null;
        if (!controller.signal.aborted) setLoading(null);
      }
    }
  }

  useEffect(() => {
    if (startsAtTop) void load('first', Math.min(firstCenter, preview.max_header_row));
    return () => {
      request.current?.abort();
      request.current = null;
    };
    // This component is remounted when the preview or worksheet changes.
  }, []);

  useLayoutEffect(() => {
    if (!anchor.current || !viewport.current) return;
    const { height, top } = anchor.current;
    viewport.current.scrollTop = top + viewport.current.scrollHeight - height;
    scrollTop.current = viewport.current.scrollTop;
    anchor.current = null;
  }, [rows]);

  function page(direction: Direction) {
    void load(direction, direction === 'first' ? Math.min(firstCenter, preview.max_header_row)
      : direction === 'earlier' ? earlierCenter(first) : laterCenter(last, preview.max_header_row));
  }

  return <section className="catalogue-panel mt-4" aria-label="Row preview">
    <div className="panel-heading"><h2>Row preview · {sheetName}</h2><span>Scroll to browse rows. Click a row number to select it.</span></div>
    {moreAbove && <div className="preview-navigation"><button className="btn btn-outline-primary btn-sm" disabled={!!loading || busy} onClick={() => page('earlier')}>Load earlier rows</button></div>}
    {rows.length > 0 && <div ref={viewport} className="table-responsive row-preview-viewport" tabIndex={0} role="region" aria-label="Scrollable worksheet rows" onScroll={event => {
      const { scrollTop: top, scrollHeight, clientHeight } = event.currentTarget;
      const previous = scrollTop.current;
      scrollTop.current = top;
      if (busy || loading || failure) return;
      if (moreBelow && top > previous && scrollHeight - top - clientHeight <= 72) page('later');
      else if (moreAbove && top < previous && top <= 48) page('earlier');
    }}>
      <table className="table preview-table mb-0">
        <caption className="visually-hidden">Worksheet rows in their original order. Suggested and selected rows are marked.</caption>
        <thead><tr><th scope="col">Row</th>{Array.from({ length: columnCount }, (_, i) => <th key={i} scope="col">Column {i + 1}</th>)}</tr></thead>
        <tbody>{rows.map(row => <tr key={row.row_index} className={[
          row.row_index === headerRow ? 'selected-preview-row' : '',
          row.row_index === preview.suggested_header_row ? 'suggested-preview-row' : '',
        ].join(' ')}>
          <th scope="row"><button className="row-choice" aria-label={`Select row ${row.row_index + 1}`} aria-pressed={row.row_index === headerRow} disabled={busy} onClick={() => select(row.row_index)}>{row.row_index + 1}</button>
            {row.row_index === preview.suggested_header_row && <small>★ SUGGESTED</small>}
            {row.row_index === headerRow && <small>SELECTED ✓</small>}
          </th>
          {Array.from({ length: columnCount }, (_, i) => <td key={i}>{row.values[i] || <span className="blank-cell">—</span>}</td>)}
        </tr>)}</tbody>
      </table>
    </div>}
    {!rows.length && !loading && !failure && <p className="p-4">No worksheet rows in this preview. Choose a different row or sheet.</p>}
    <div className="preview-footer">
      {rows.length > 0 && <span>Rows {first + 1}–{last + 1} loaded. </span>}
      {windowState.column_count > preview.preview_max_columns
        ? `Showing the first ${preview.preview_max_columns} columns; extraction preserves all ${windowState.column_count}.`
        : 'All source columns shown.'}
      {rows.length > 0 && !moreBelow && windowState.rows_truncated && <span> Preview limit reached.</span>}
      {loading && <p role="status" className="mb-0 mt-2">Loading worksheet rows…</p>}
      {failure && <div role="alert" className="mt-2">{failure.message} <button className="btn btn-outline-primary btn-sm" disabled={busy} onClick={() => page(failure.direction)}>Retry loading rows</button></div>}
      {moreBelow && !failure && <button className="btn btn-outline-primary btn-sm ms-2" disabled={!!loading || busy} onClick={() => page('later')}>Load more rows</button>}
    </div>
  </section>;
}
