import { useEffect, useRef, useState } from 'react';
import { extractRoster, getFile, getHeaders, getPreview } from './ingestionApi';
import type { Preview, SourceFile, SourceHeader } from './ingestionApi';
import { workspaceLink } from './workspaceRoutes';
const message = (error: unknown) => error instanceof Error ? error.message : 'Request failed. Please retry.';
const formatSize = (bytes: number) => `${Math.max(1, Math.round(bytes / 1024))} KB`;
const displayHeader = (text: string | null, label = 'Blank') => text === null ? 'None' : text.trim() ? text : `[${label}]`;
function ExtractedHeaders({ headers }: { headers: SourceHeader[] }) {
  return <section className="catalogue-panel mt-4" aria-label="Extracted headers">
    <div className="panel-heading"><h2>Extracted headers</h2><span>{headers.length} physical columns</span></div>
    <div className="table-responsive"><table className="table extraction-table align-middle mb-0">
      <caption className="visually-hidden">Raw headers and limited structural context. No canonical mapping has been performed.</caption>
      <thead><tr>{['Position', 'Raw header', 'Normalized header', 'Data type', 'Sample values', 'Neighbors'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{headers.map(header => <tr key={header.source_header_id}>
        <td><strong>{header.column_letter}</strong><span className="column-description">Index {header.column_index}</span></td>
        <td className="raw-cell">{displayHeader(header.raw_header, `Blank column ${header.column_index + 1}`)}</td>
        <td>{header.normalized_header || <span className="text-secondary">Empty</span>}</td>
        <td><code className="type-label">{header.inferred_data_type}</code></td>
        <td>{header.sample_values.length ? <ul className="sample-list">{header.sample_values.map((sample, index) => <li key={index}>{sample}</li>)}</ul> : <span className="text-secondary">No samples</span>}</td>
        <td><div>Left: {displayHeader(header.neighbor_headers.left)}</div><div className="mt-1">Right: {displayHeader(header.neighbor_headers.right)}</div></td>
      </tr>)}</tbody>
    </table></div>
  </section>;
}

export default function HeaderDetection({ fileId, initialSheet = '' }: { fileId: string; initialSheet?: string }) {
  const [file, setFile] = useState<SourceFile | null>(null);
  const [sheetId, setSheetId] = useState(initialSheet);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [headerRow, setHeaderRow] = useState<number | null>(null);
  const [headers, setHeaders] = useState<SourceHeader[]>([]);
  const [busy, setBusy] = useState('Loading file…');
  const [error, setError] = useState('');
  const [samplingNotice, setSamplingNotice] = useState('');
  const [attempt, setAttempt] = useState(0);
  const inFlight = useRef(false);
  const selectedSheet = file?.sheets.find(sheet => sheet.source_sheet_id === sheetId);
  const stale = headers.length > 0 && (headerRow !== selectedSheet?.selected_header_row || !selectedSheet.is_selected);
  const canMap = !!file?.extraction?.mapping_enabled && file.extraction.sheet_id === sheetId && headerRow === file.extraction.header_row && !busy && !error;
  useEffect(() => {
    const controller = new AbortController(); setBusy('Loading file…'); setError('');
    getFile(fileId, controller.signal).then(value => {
      if (controller.signal.aborted) return;
      window.localStorage.setItem('mapper.output', value.output_schema_id || '');
      setFile(value); setSheetId(previous => previous || value.sheets.find(s => s.is_selected)?.source_sheet_id || value.sheets[0]?.source_sheet_id || '');
    }).catch(e => { if (!controller.signal.aborted) setError(message(e)); }).finally(() => { if (!controller.signal.aborted) setBusy(''); });
    return () => controller.abort();
  }, [fileId, attempt]);
  useEffect(() => {
    const refresh = () => { if (!inFlight.current) setAttempt(value => value + 1); };
    const visible = () => { if (document.visibilityState === 'visible') refresh(); };
    window.addEventListener('focus', refresh); document.addEventListener('visibilitychange', visible);
    return () => { window.removeEventListener('focus', refresh); document.removeEventListener('visibilitychange', visible); };
  }, []);
  useEffect(() => {
    if (!file || !sheetId) return;
    const controller = new AbortController(); setBusy('Loading sheet preview…'); setError(''); setPreview(null); setHeaders([]); setHeaderRow(null);
    const sheet = file.sheets.find(s => s.source_sheet_id === sheetId);
    const query = new URLSearchParams(window.location.hash.split('?')[1] || '');
    const proposed = query.get('sheet') === sheetId && query.has('row') ? Number(query.get('row')) : null;
    const row = proposed !== null && Number.isInteger(proposed) && proposed >= 0 ? proposed : sheet?.selected_header_row ?? null;
    Promise.all([getPreview(fileId, sheetId, row, controller.signal), getHeaders(fileId, sheetId, controller.signal)]).then(([next, saved]) => {
      if (controller.signal.aborted) return;
      setPreview(next); setHeaders(saved); setHeaderRow(row ?? (next.detection_status === 'confident' ? next.suggested_header_row : null));
    }).catch(e => { if (!controller.signal.aborted) setError(message(e)); }).finally(() => { if (!controller.signal.aborted) setBusy(''); });
    return () => controller.abort();
  }, [file, fileId, sheetId]);
  function selectHeaderRow(row: number | null) { setHeaderRow(row); window.history.replaceState(null, '', workspaceLink('headers', fileId, sheetId, undefined, row)); }
  function selectSheet(id: string) { setSheetId(id); window.history.replaceState(null, '', workspaceLink('headers', fileId, id)); }
  async function refreshPreview() {
    setBusy('Loading row preview…'); setError('');
    try { setPreview(await getPreview(fileId, sheetId, headerRow)); } catch (e) { setError(message(e)); } finally { setBusy(''); }
  }
  async function extract() {
    if (!file || headerRow === null || inFlight.current) return;
    inFlight.current = true; setBusy('Pending · Extracting…'); setError('');
    const controller = new AbortController(); const expected = selectedSheet?.current_extraction_revision ?? 0;
    try {
      let result;
      try { result = await extractRoster(fileId, sheetId, headerRow, controller.signal, false, expected); }
      catch (e) {
        if (message(e).startsWith('Re-extraction preserves saved mappings') && window.confirm('Create a new extraction revision? Saved mappings will remain available in Mapping History.')) result = await extractRoster(fileId, sheetId, headerRow, controller.signal, true, expected);
        else throw e;
      }
      setSamplingNotice(result.sampling_notice + (result.sampling_truncated ? ' The remaining rows were not scanned.' : ''));
      window.history.replaceState(null, '', workspaceLink('headers', fileId, sheetId, undefined, headerRow));
      setFile(await getFile(fileId));
    } catch (e) {
      setError(message(e));
      try { const current = await getFile(fileId); if (current.extraction?.revision !== file.extraction?.revision) setFile(current); } catch { /* Retain the actionable failure. */ }
    } finally { inFlight.current = false; setBusy(''); }
  }
  return <>
    <a className="btn btn-outline-primary mb-3" href={workspaceLink()}>Back to Mapping Workspace</a>
    <div className="eyebrow">HEADER DETECTION</div><h1>Header Detection</h1>
    <p className="page-intro">Choose one worksheet and one header row, confirm the preview, then extract.</p>
    {busy && <p role="status"><span className="spinner-border spinner-border-sm me-2" />{busy}</p>}
    {error && <section className="alert alert-danger" role="alert"><strong>Extraction Failed — Retry</strong><p>{error}</p><button className="btn btn-outline-danger" disabled={!!busy} onClick={() => setAttempt(value => value + 1)}>Retry / Review</button></section>}
    {file && <>
      <section className="file-summary" aria-label="Uploaded file"><div><strong>{file.original_filename}</strong><div>{formatSize(file.file_size_bytes)} · {file.file_type.toUpperCase()} · <span data-testid="file-status">{canMap ? 'Header Extracted' : 'Pending · confirm this extraction'}</span></div>{file.filename_parse_status && <p className="small mb-0 mt-2">Roster context: {file.filename_parse_status === 'parsed' ? [file.lob, file.state, file.roster_id, file.provider_name].join(' · ') : 'Filename does not match LOB_state_rosterID_ProviderName_datetime; Tier 1 will be skipped.'}</p>}</div><div><span className="source-label">Stored locally</span>{file.output_schema_id && <p className="small mt-2">Source LOB: {file.source_lob ?? file.lob}<br />Output schema: {file.output_schema_id} · v{file.output_schema_version}</p>}</div></section>
      <section className="note-card selection-panel mt-4" aria-label="Sheet and header selection">
        <div className="row g-4 align-items-end">
          <div className="col-md-5"><label htmlFor="sheet-selector" className="form-label">Worksheet</label><select className="form-select" id="sheet-selector" value={sheetId} disabled={!!busy} onChange={event => selectSheet(event.target.value)}>{file.sheets.map(sheet => <option key={sheet.source_sheet_id} value={sheet.source_sheet_id}>{sheet.sheet_name}</option>)}</select></div>
          <div className="col-md-4"><label htmlFor="header-row" className="form-label">Header row <span className="text-secondary">(starts at 1)</span></label><input className="form-control" id="header-row" type="number" min={1} max={(preview?.max_header_row ?? 9999) + 1} value={headerRow === null ? '' : headerRow + 1} disabled={!!busy} placeholder="Choose a row" onChange={event => { const value = event.target.valueAsNumber; selectHeaderRow(Number.isInteger(value) && value >= 1 ? value - 1 : null); }} /></div>
          <div className="col-md-3"><button className="btn btn-outline-primary w-100" disabled={!!busy || !preview} onClick={() => void refreshPreview()}>Preview selected row</button></div>
        </div>
        {preview && <div className={`detection-note ${preview.detection_status !== 'confident' ? 'uncertain' : ''}`}>
          <strong>{preview.suggested_header_row === null ? 'No header candidate found.' : `Suggested header: row ${preview.suggested_header_row + 1}.`}</strong>{' '}
          {preview.detection_status === 'confident' ? 'Suggested by structural checks. Confirm the row before extraction.' : preview.detection_status === 'ambiguous' ? 'Ambiguous suggestion — inspect the preview and explicitly choose a row.' : 'Choose a non-blank header row manually.'}
          {preview.suggested_header_row !== null && <button className="btn btn-sm btn-link" disabled={!!busy} onClick={() => selectHeaderRow(preview.suggested_header_row)}>Use suggested row</button>}
          <details><summary>Detection scores</summary><ul className="candidate-scores">{preview.candidate_scores.map(candidate => <li key={candidate.row_index}>Row {candidate.row_index + 1}: {candidate.score.toFixed(3)}</li>)}</ul></details>
        </div>}
      </section>
      {preview && <section className="catalogue-panel mt-4" aria-label="Row preview"><div className="panel-heading"><h2>Row preview · {selectedSheet?.sheet_name}</h2><span>Click a row number to select it</span></div>
        {!preview.rows.length ? <p className="p-4">This sheet has no meaningful rows. Choose another sheet or file.</p> : <div className="table-responsive"><table className="table preview-table mb-0"><caption className="visually-hidden">Bounded source row preview. Suggested and selected rows are marked.</caption><thead><tr><th scope="col">Row</th>{Array.from({ length: Math.min(preview.column_count, preview.preview_max_columns) }, (_, index) => <th key={index} scope="col">Column {index + 1}</th>)}</tr></thead><tbody>{preview.rows.map(row => <tr key={row.row_index} className={row.row_index === headerRow ? 'selected-preview-row' : ''}><th scope="row"><button className="row-choice" aria-label={`Select row ${row.row_index + 1}`} disabled={!!busy} onClick={() => selectHeaderRow(row.row_index)}>{row.row_index + 1}</button>{row.row_index === preview.suggested_header_row && <small>Suggested</small>}{row.row_index === headerRow && <small>Selected</small>}</th>{Array.from({ length: Math.min(preview.column_count, preview.preview_max_columns) }, (_, index) => <td key={index}>{row.values[index] || <span className="blank-cell">—</span>}</td>)}</tr>)}</tbody></table></div>}
        <div className="preview-footer">Up to 3 rows before and 5 after the chosen row. {preview.column_count > preview.preview_max_columns ? `Showing the first ${preview.preview_max_columns} columns; extraction preserves all ${preview.column_count}.` : 'All source columns shown.'}</div>
      </section>}
      <div className="extraction-action"><div><strong>Confirm your selection</strong><p>Headers and limited context will be saved locally. No canonical mapping is performed.</p></div><button className="btn btn-primary" disabled={!!busy || headerRow === null || !preview || !preview.rows.length || headerRow > preview.max_header_row} onClick={() => void extract()}>{headers.length ? 'Re-extract headers' : 'Extract Headers'}</button></div>
      {stale && <p className="alert alert-warning" role="status">Selection changed. Extract this sheet and header row before mapping. Previous saved mappings remain in Mapping History.</p>}
      {!stale && headers.length > 0 && <><ExtractedHeaders headers={headers} /><p className="sampling-notice">{samplingNotice || 'Limited samples from the stored extraction.'}</p></>}
      <div className="workspace-actions"><a className="btn btn-outline-primary" href={workspaceLink()}>Back</a>
      {canMap ? <a className="btn btn-primary" href={workspaceLink('mapping', fileId, sheetId, file.extraction!.revision)}>Manual Mapping</a> : <><button className="btn btn-primary" disabled aria-describedby="mapping-explanation">Manual Mapping</button><span id="mapping-explanation">Extract headers successfully before mapping.</span></>}
      </div>
    </>}
  </>;
}
