import { listOutputSchemas } from './outputSchemaApi';
import type { OutputSchema } from './outputSchemaApi';
import { useCallback, useEffect, useRef, useState } from 'react';
import { extractRoster, getFile, getHeaders, getPreview, listFiles, uploadRoster } from './ingestionApi';
import type { Preview, SourceFile, SourceHeader } from './ingestionApi';
import ManualMapping from './ManualMapping';

function message(error: unknown) { return error instanceof Error ? error.message : 'An unexpected error occurred. Please try again.'; }
function currentFileId() { return new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('file'); }
function formatSize(bytes: number) { return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`; }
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

export default function MappingWorkspace({ onDirtyChange }: { onDirtyChange?: (dirty: boolean) => void }) {
  const [schemas, setSchemas] = useState<OutputSchema[]>([]);
  const [outputSchemaId, setOutputSchemaId] = useState('');
  useEffect(() => { let active = true; listOutputSchemas().then(items => { if (active) { setSchemas(items); setOutputSchemaId(items.find(item => item.output_schema_id === 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1')?.output_schema_id ?? ''); } }).catch(() => {}); return () => { active = false; }; }, []);
  const [file, setFile] = useState<SourceFile | null>(null);
  const [sheetId, setSheetId] = useState('');
  const [preview, setPreview] = useState<Preview | null>(null);
  const [headerRow, setHeaderRow] = useState<number | null>(null);
  const [headers, setHeaders] = useState<SourceHeader[]>([]);
  const [extractedRow, setExtractedRow] = useState<number | null>(null);
  const [busy, setBusy] = useState('');
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState('');
  const [samplingNotice, setSamplingNotice] = useState('');
  const [dragging, setDragging] = useState(false);
  const [mappingOpen, setMappingOpen] = useState(false);
  const [mappingDirty, setMappingDirty] = useState(false);
  const [mappingEpoch, setMappingEpoch] = useState(0);
  const [storedFiles, setStoredFiles] = useState<Pick<SourceFile, 'source_file_id' | 'original_filename' | 'file_type' | 'status'>[] | null>(null);
  const [reopenId, setReopenId] = useState('');
  const updateMappingDirty = useCallback((dirty: boolean) => { setMappingDirty(dirty); onDirtyChange?.(dirty); }, [onDirtyChange]);
  const allowDiscard = () => !mappingDirty || window.confirm('Discard unsaved mapping edits before changing this file, sheet, or extraction?');
  const operation = useRef<AbortController | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const selectedSheet = file?.sheets.find(sheet => sheet.source_sheet_id === sheetId);
  const stale = headers.length > 0 && headerRow !== extractedRow;

  function selectHeaderRow(next: number | null) {
    if (next === headerRow || !allowDiscard()) return;
    setMappingOpen(false); updateMappingDirty(false); setHeaderRow(next);
  }
  function selectSheet(next: string) {
    if (next === sheetId || !allowDiscard()) return;
    setMappingOpen(false); updateMappingDirty(false); setSheetId(next);
  }

  function begin() { operation.current?.abort(); const controller = new AbortController(); operation.current = controller; setError(''); return controller; }

  function acceptFile(metadata: SourceFile) {
    setMappingOpen(false); updateMappingDirty(false);
    setFile(metadata);
    const sheet = metadata.sheets.find(item => item.is_selected) ?? metadata.sheets[0];
    setSheetId(sheet?.source_sheet_id ?? '');
  }

  useEffect(() => {
    const controller = new AbortController(); operation.current = controller;
    const id = currentFileId();
    if (id) {
      setBusy('Reopening stored file…');
      getFile(id, controller.signal).then(metadata => {
        if (!controller.signal.aborted) acceptFile(metadata);
      }).catch(error => { if (!controller.signal.aborted) setError(message(error)); })
        .finally(() => { if (!controller.signal.aborted) setBusy(''); });
    }
    return () => operation.current?.abort();
  }, []);

  useEffect(() => {
    if (!file || !sheetId) return;
    const controller = begin();
    setBusy('Loading sheet preview…'); setPreview(null); setHeaders([]); setExtractedRow(null); setHeaderRow(null); setSamplingNotice('');
    const sheet = file.sheets.find(item => item.source_sheet_id === sheetId);
    Promise.all([getPreview(file.source_file_id, sheetId, sheet?.selected_header_row ?? null, controller.signal),
      getHeaders(file.source_file_id, sheetId, controller.signal)])
      .then(([nextPreview, storedHeaders]) => {
        if (controller.signal.aborted) return;
        setPreview(nextPreview);
        setHeaderRow(sheet?.selected_header_row ?? (nextPreview.detection_status === 'confident' ? nextPreview.suggested_header_row : null));
        setHeaders(storedHeaders); setExtractedRow(sheet?.selected_header_row ?? null);
      }).catch(error => { if (!controller.signal.aborted) setError(message(error)); })
      .finally(() => { if (!controller.signal.aborted) setBusy(''); });
    return () => controller.abort();
    // The source file changes only on upload/reopen. Row edits do not reload stored results.
  }, [file?.source_file_id, sheetId]);

  async function upload(next: File | undefined) {
    if (!next) return;
    if (!allowDiscard()) { if (fileInput.current) fileInput.current.value = ''; return; }
    if (!/\.(xlsx|csv)$/i.test(next.name)) { setError('Unsupported file type. Choose an .xlsx or UTF-8 .csv file.'); return; }
    if (!next.size) { setError('File is empty. Choose a roster containing headers and data.'); return; }
    const controller = begin(); setBusy('Uploading file…'); setProgress(0);
    try {
      const metadata = await uploadRoster(next, percent => {
        if (!controller.signal.aborted) { setProgress(percent); if (percent === 100) setBusy('Validating and parsing file…'); }
      }, controller.signal, outputSchemaId || undefined);
      if (controller.signal.aborted) return;
      window.history.replaceState(null, '', `#workspace?file=${encodeURIComponent(metadata.source_file_id)}`);
      acceptFile(metadata);
    } catch (error) { if (!controller.signal.aborted) setError(message(error)); }
    finally { if (!controller.signal.aborted) setBusy(''); if (fileInput.current) fileInput.current.value = ''; }
  }

  async function refreshPreview() {
    if (!file || !sheetId) return;
    const controller = begin(); setBusy('Loading row preview…');
    try {
      const next = await getPreview(file.source_file_id, sheetId, headerRow, controller.signal);
      if (!controller.signal.aborted) setPreview(next);
    } catch (error) { if (!controller.signal.aborted) setError(message(error)); }
    finally { if (!controller.signal.aborted) setBusy(''); }
  }

  async function showStoredFiles() {
    setBusy('Loading stored roster list…'); setError('');
    try { setStoredFiles(await listFiles()); }
    catch (error) { setError(message(error)); }
    finally { setBusy(''); }
  }

  async function reopen() {
    if (!reopenId || !allowDiscard()) return;
    const controller = begin(); setBusy('Reopening stored file…');
    try {
      const metadata = await getFile(reopenId, controller.signal);
      if (controller.signal.aborted) return;
      window.history.replaceState(null, '', `#workspace?file=${encodeURIComponent(metadata.source_file_id)}`);
      acceptFile(metadata); setStoredFiles(null);
    } catch (error) { if (!controller.signal.aborted) setError(message(error)); }
    finally { if (!controller.signal.aborted) setBusy(''); }
  }

  async function extract() {
    if (!file || headerRow === null) return;
    if (!allowDiscard()) return;
    const controller = begin(); setBusy('Extracting and saving headers…');
    try {
      let result;
      try { result = await extractRoster(file.source_file_id, sheetId, headerRow, controller.signal); }
      catch (error) {
        if (!controller.signal.aborted && message(error).startsWith('Re-extraction preserves saved mappings')
          && window.confirm('Create a new extraction revision? Saved mappings will remain available in Mapping History.')) {
          result = await extractRoster(file.source_file_id, sheetId, headerRow, controller.signal, true);
        } else throw error;
      }
      if (controller.signal.aborted) return;
      setHeaders(result.headers); setExtractedRow(result.header_row);
      setMappingOpen(false); updateMappingDirty(false); setMappingEpoch(value => value + 1);
      setSamplingNotice(result.sampling_notice + (result.sampling_truncated ? ' The remaining rows were not scanned.' : ''));
      setFile(previous => previous ? { ...previous, status: 'parsed', sheets: previous.sheets.map(sheet => ({
        ...sheet, is_selected: sheet.source_sheet_id === sheetId,
        selected_header_row: sheet.source_sheet_id === sheetId ? headerRow : sheet.selected_header_row,
      })) } : null);
    } catch (error) { if (!controller.signal.aborted) setError(message(error)); }
    finally { if (!controller.signal.aborted) setBusy(''); }
  }

  return <>
    <div className="eyebrow">ROSTER WORKSPACE · PHASE 3</div>
    <h1>Mapping Workspace</h1>
    <p className="page-intro">Upload a roster, confirm its header row, and inspect the structure before mapping.</p>
    <section className={`upload-zone ${dragging ? 'dragging' : ''}`} aria-labelledby="upload-heading"
      onDragOver={event => { event.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)}
      onDrop={event => { event.preventDefault(); setDragging(false); if (!busy) void upload(event.dataTransfer.files[0]); }}>
      <div className="upload-symbol" aria-hidden="true">↥</div><div className="flex-grow-1"><h2 id="upload-heading">Start with a roster file</h2><p>Drop an .xlsx or UTF-8 .csv here, or choose a file. Files stay in local application storage.</p></div>
      <div className="mb-3"><label htmlFor="output-schema" className="form-label">Output schema</label><select id="output-schema" className="form-select" value={outputSchemaId} disabled={!!busy} onChange={event => setOutputSchemaId(event.target.value)}><option value="">Legacy catalogue (no output schema)</option>{schemas.map(schema => <option key={schema.output_schema_id} value={schema.output_schema_id}>{schema.schema_name} · v{schema.version}</option>)}</select><p className="small text-secondary mt-2">LOB Target is the final output column; MEDICAID is source context.</p></div><label className={`btn btn-primary ${busy ? 'disabled' : ''}`}>Choose file<input ref={fileInput} aria-label="Roster file" className="visually-hidden" type="file" accept=".xlsx,.csv" disabled={!!busy} onChange={event => void upload(event.target.files?.[0])} /></label>
    </section>
    <div className="mt-3"><button className="btn btn-outline-primary" disabled={!!busy} onClick={() => void showStoredFiles()}>Open stored roster</button></div>
    {storedFiles && <section className="note-card mt-3" aria-label="Stored roster chooser"><label className="form-label" htmlFor="stored-roster">Recent local uploads (up to 50)</label><div className="d-flex gap-2"><select className="form-select form-select-sm" id="stored-roster" value={reopenId} onChange={event => setReopenId(event.target.value)}><option value="">Choose a stored roster…</option>{storedFiles.map(item => <option key={item.source_file_id} value={item.source_file_id}>{item.original_filename} · {item.status} · {item.source_file_id.slice(0, 8)}</option>)}</select><button className="btn btn-primary" disabled={!reopenId || !!busy} onClick={() => void reopen()}>Open roster</button></div>{!storedFiles.length && <p>No stored rosters yet. Upload a file to begin.</p>}</section>}
    {busy && <div className="operation-status" role="status"><span className="spinner-border spinner-border-sm me-2" aria-hidden="true" />{busy}{busy.startsWith('Uploading') && <progress className="ms-3" max={100} value={progress} aria-label="Upload progress" />}</div>}
    {error && <div role="alert" className="alert alert-danger mt-3">{error}<button className="btn btn-sm btn-outline-danger ms-3" onClick={() => setError('')}>Dismiss</button></div>}
    {!file && !busy && <div className="ingestion-intro"><span className="badge phase-badge">LOCAL BY DEFAULT</span><h2>Inspect first. Map with context.</h2><p>Confirm the right sheet and header row before extracting. Duplicate and blank headers keep their own column positions.</p><a href="#canonical">Explore canonical columns <span aria-hidden="true">↗</span></a></div>}
    {file && <>
      <section className="file-summary" aria-label="Uploaded file"><div><strong>{file.original_filename}</strong><div>{formatSize(file.file_size_bytes)} · {file.file_type.toUpperCase()} · <span data-testid="file-status">{file.status === 'parsed' ? 'Extracted and saved' : 'Uploaded · ready to inspect'}</span></div>{file.filename_parse_status && <p className="small mb-0 mt-2">Roster context: {file.filename_parse_status === 'parsed' ? [file.lob, file.state, file.roster_id, file.provider_name].join(' · ') : 'Filename does not match LOB_state_rosterID_ProviderName_datetime; Tier 1 will be skipped.'}</p>}</div><div><span className="source-label">Stored locally</span>{file.output_schema_id && <p className="small mt-2">Source LOB: {file.source_lob ?? file.lob}<br />Output schema: {file.output_schema_id} · v{file.output_schema_version}</p>}</div></section>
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
      <div className="extraction-action"><div><strong>Confirm your selection</strong><p>Headers and limited context will be saved locally. No canonical mapping is performed.</p></div><button className="btn btn-primary" disabled={!!busy || headerRow === null || !preview || !preview.rows.length} onClick={() => void extract()}>{headers.length ? 'Re-extract headers' : 'Extract Headers'}</button></div>
      {stale && <div className="alert alert-warning" role="alert">Header row changed. Previous results are hidden until you re-extract. The last saved extraction is preserved if the next extraction fails.</div>}
      {!stale && headers.length > 0 && <>
        <div className="workspace-view-switch" aria-label="Workspace view">
          <button className={`btn ${!mappingOpen ? 'btn-primary' : 'btn-outline-primary'}`} onClick={() => { if (allowDiscard()) setMappingOpen(false); }}>Inspect source</button>
          <button className={`btn ${mappingOpen ? 'btn-primary' : 'btn-outline-primary'}`} onClick={() => setMappingOpen(true)}>Manual mapping</button>
        </div>
        {mappingOpen ? <ManualMapping key={`${file.source_file_id}-${sheetId}-${mappingEpoch}`} fileId={file.source_file_id} sheetId={sheetId} onDirtyChange={updateMappingDirty} />
          : <><ExtractedHeaders headers={headers} /><p className="sampling-notice">{samplingNotice || 'Limited sample values from the stored extraction. Treat previews and samples as sensitive.'}</p></>}
      </>}
    </>}
  </>;
}
