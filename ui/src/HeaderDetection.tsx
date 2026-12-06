import { useEffect, useRef, useState } from 'react';
import { extractRoster, getFile, getHeaders, getPreview } from './ingestionApi';
import type { Preview, SourceFile, SourceHeader } from './ingestionApi';
import { workspaceLink } from './workspaceRoutes';
import { getSheetCard, headerAction } from './sheetWorkflowApi';
import { HeaderDate } from './SheetDates';
import type { SheetCard } from './sheetWorkflowApi';
import HeaderRowPreview from './HeaderRowPreview';
const message = (error: unknown) => error instanceof Error ? error.message : 'Request failed. Please retry.';
const formatSize = (bytes: number) => `${Math.max(1, Math.round(bytes / 1024))} KB`;
const displayHeader = (text: string | null, label = 'Blank') => text === null ? 'None' : text.trim() ? text : `[${label}]`;
function ExtractedHeaders({ headers }: { headers: SourceHeader[] }) {
  const [detail, setDetail] = useState<SourceHeader | null>(null);
  return <section className="catalogue-panel mt-4" aria-label="Extracted headers">
    <div className="panel-heading"><h2>Extracted headers</h2><span>{headers.length} physical columns</span></div>
    <p className="px-3">At most five row slots are visible. Scroll inside this box to see every header.</p>
    <div className="extracted-header-viewport" tabIndex={0} aria-label="Scrollable extracted headers" role="region">{headers.map(h => <div className="extracted-header-slot" key={h.source_header_id}><strong>{h.column_letter}</strong><div className="full-header-text" title={h.raw_header}>{displayHeader(h.raw_header)}</div><button className="btn btn-outline-primary btn-sm" onClick={() => setDetail(h)}>Details {h.column_letter}</button></div>)}</div>
    {detail && <div className="p-3 note-card"><button className="btn btn-link" onClick={() => setDetail(null)}>Close header details</button><p className="raw-cell">{detail.raw_header}</p><p>Normalized: {detail.normalized_header} · Type: {detail.inferred_data_type}</p><p>Samples: {detail.sample_values.join(' · ') || 'None'}</p><p>Left: {displayHeader(detail.neighbor_headers.left)} · Right: {displayHeader(detail.neighbor_headers.right)}</p></div>}
  </section>;
}

export default function HeaderDetection({ fileId, initialSheet = '', onDirtyChange }: { fileId: string; initialSheet?: string; onDirtyChange?: (dirty: boolean) => void }) {
  const [card, setCard] = useState<SheetCard | null>(null);
  const [sheetType, setSheetType] = useState('');
  const [file, setFile] = useState<SourceFile | null>(null);
  const [sheetId, setSheetId] = useState(initialSheet);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewWindow, setPreviewWindow] = useState(0);
  const [headerRow, setHeaderRow] = useState<number | null>(null);
  const [headers, setHeaders] = useState<SourceHeader[]>([]);
  const [busy, setBusy] = useState('Loading file…');
  const [error, setError] = useState('');
  const [samplingNotice, setSamplingNotice] = useState('');
  const [attempt, setAttempt] = useState(0);
  const inFlight = useRef(false);
  const selectedSheet = file?.sheets.find(sheet => sheet.source_sheet_id === sheetId);
  const stale = headers.length > 0 && (headerRow !== selectedSheet?.selected_header_row);
  const canMap = !!card?.mapping_enabled && card.source_sheet_id === sheetId && headerRow === card.header_row && !busy && !error;
  useEffect(() => { onDirtyChange?.(!!card && (card.header_status === 'extracted_unconfirmed' || stale)); return () => onDirtyChange?.(false); }, [card, stale, onDirtyChange]);
  useEffect(() => {
    const controller = new AbortController(); setBusy('Loading file…'); setError('');
    getFile(fileId, controller.signal).then(value => {
      if (controller.signal.aborted) return;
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
    Promise.all([getPreview(fileId, sheetId, row, controller.signal), getHeaders(fileId, sheetId, controller.signal), getSheetCard(fileId, sheetId, controller.signal)]).then(([next, saved, state]) => {
      if (controller.signal.aborted) return;
      setPreview(next); setPreviewWindow(0); setHeaders(saved); setCard(state); setSheetType(state.sheet_type || '');
      setHeaderRow(row ?? state.header_row ?? next.suggested_header_row);
    }).catch(e => { if (!controller.signal.aborted) setError(message(e)); }).finally(() => { if (!controller.signal.aborted) setBusy(''); });
    return () => controller.abort();
  }, [file, fileId, sheetId]);
  function selectHeaderRow(row: number | null) { setHeaderRow(row); window.history.replaceState(null, '', workspaceLink('headers', fileId, sheetId, undefined, row)); }
  async function refreshPreview() {
    setBusy('Loading row preview…'); setError('');
    try { setPreview(await getPreview(fileId, sheetId, headerRow)); setPreviewWindow(value => value + 1); } catch (e) { setError(message(e)); } finally { setBusy(''); }
  }
  async function extract() {
    if (!file || headerRow === null || inFlight.current) return;
    inFlight.current = true; setBusy('Pending · Extracting…'); setError('');
    const controller = new AbortController(); const expected = selectedSheet?.current_extraction_revision ?? 0;
    try {
      let result;
      try { result = await extractRoster(fileId, sheetId, headerRow, controller.signal, false, expected); }
      catch (e) {
        if (message(e).startsWith('Re-extraction preserves saved mappings') && window.confirm('Save a new version of the headers? Earlier mappings will be available in Past Mappings.')) result = await extractRoster(fileId, sheetId, headerRow, controller.signal, true, expected);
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
  async function confirmHeaders() {
    if (!card || inFlight.current) return;
    inFlight.current = true; setBusy('Saving headers…'); setError('');
    try { setCard(await headerAction(card, 'confirm', { header_row: headerRow, ...(sheetType ? { sheet_type: sheetType } : {}) })); onDirtyChange?.(false); }
    catch (e) { setError(message(e)); } finally { inFlight.current = false; setBusy(''); }
  }
  async function rejectSheet() {
    if (!card || inFlight.current) return;
    const reason = window.prompt('Reason for rejecting this sheet (siblings will be kept)');
    if (!reason?.trim()) return;
    inFlight.current = true; setBusy('Rejecting sheet…');
    try { await headerAction(card, 'reject', { reason }); onDirtyChange?.(false); window.location.hash = 'header-history'; }
    catch (e) { setError(message(e)); } finally { inFlight.current = false; setBusy(''); }
  }
  async function reopenSheet() {
    if (!card || inFlight.current) return;
    const reason = window.prompt('Why are you reopening this sheet?');
    if (!reason?.trim()) return;
    inFlight.current = true; setBusy('Reopening sheet…'); setError('');
    try { setCard(await headerAction(card, 'reopen', { reason })); }
    catch (e) { setError(message(e)); } finally { inFlight.current = false; setBusy(''); }
  }
  return <>
    <a className="btn btn-outline-primary mb-3" href="#headers">Back to sheets to review</a>
    <h1>Review Headers</h1>
    <p className="page-intro">Check the selected row, then extract and save the column names. You can choose a different row if needed.</p>
    {busy && <p role="status"><span className="spinner-border spinner-border-sm me-2" />{busy}</p>}
    {error && <section className="alert alert-danger" role="alert"><strong>Extraction Failed — Retry</strong><p>{error}</p><button className="btn btn-outline-danger" disabled={!!busy} onClick={() => setAttempt(value => value + 1)}>Retry / Review</button></section>}
    {file && <>
      <section className="file-summary" aria-label="Uploaded file"><div><strong>{file.original_filename}</strong><div>{formatSize(file.file_size_bytes)} · {file.file_type.toUpperCase()} · <span data-testid="file-status">{canMap ? 'Header Extracted' : 'Pending · confirm this extraction'}</span></div>{file.filename_parse_status && <p className="small mb-0 mt-2">Roster context: {file.filename_parse_status === 'parsed' ? [file.lob, file.state, file.roster_id, file.provider_name].join(' · ') : 'Filename does not match LOB_state_rosterID_ProviderName_datetime; Tier 1 will be skipped.'}</p>}</div><div><span className="source-label">Stored locally</span>{file.output_schema_id && <p className="small mt-2">Source LOB: {file.source_lob ?? file.lob}<br />Output schema: {file.output_schema_id} · v{file.output_schema_version}</p>}</div></section>
      {selectedSheet && <p className="mt-3 mb-0"><strong>Sheet:</strong> {selectedSheet.sheet_name}</p>}
      {card && <HeaderDate card={card} />}
      {card?.header_status === 'rejected' && <p className="alert alert-danger mt-3">This sheet was rejected{card.rejection_reason ? `. Reason: ${card.rejection_reason}` : '.'} Reopen it to review the headers again.</p>}
      <section className="note-card selection-panel mt-4" aria-label="Header row selection">
        <div className="row g-3 align-items-end">
          <div className="col-sm-5 col-lg-3"><label htmlFor="header-row" className="form-label">Header row <span className="text-secondary">(starts at 1)</span></label><input className="form-control" id="header-row" type="number" min={1} max={(preview?.max_header_row ?? 9999) + 1} value={headerRow === null ? '' : headerRow + 1} disabled={!!busy} placeholder="Choose a row" onChange={event => { const value = event.target.valueAsNumber; selectHeaderRow(Number.isInteger(value) && value >= 1 ? value - 1 : null); }} /></div>
          <div className="col-sm-auto"><button className="btn btn-outline-primary" disabled={!!busy || !preview} onClick={() => void refreshPreview()}>Preview selected row</button></div>
        </div>
        {preview && <div className={`detection-note ${preview.detection_status !== 'confident' ? 'uncertain' : ''}`}>
          <strong>{preview.suggested_header_row === null ? 'No header candidate found.' : `Suggested header: row ${preview.suggested_header_row + 1}.`}</strong>{' '}
          {preview.detection_status === 'confident' ? preview.suggestion_source === 'confirmed_header' ? 'Reused from the database’s confirmed header row. Re-extract only if you want to revise it.' : 'Check the column names before extracting.' : preview.detection_status === 'ambiguous' ? 'Ambiguous suggestion. Check the column names and choose another row if needed.' : 'Choose a row that contains column names.'}
          {preview.suggested_header_row !== null && headerRow !== preview.suggested_header_row && <button className="btn btn-sm btn-link" disabled={!!busy} onClick={() => selectHeaderRow(preview.suggested_header_row)}>Use suggested row</button>}
          {preview.candidate_scores.length > 0 && <details><summary>Header detection scores and reasons</summary><p className="small mt-2">Scores rank the rows using label and layout checks. They are not probabilities. You can always choose a different row.</p><ol className="mb-0">{preview.candidate_scores.map(candidate => <li key={candidate.row_index} className="mb-2"><strong>Row {candidate.row_index + 1}: {candidate.score.toFixed(3)}</strong>{candidate.reasons && <ul>{candidate.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>}</li>)}</ol></details>}
        </div>}
      </section>
      {preview && <HeaderRowPreview key={`${sheetId}:${previewWindow}`} fileId={fileId} sheetId={sheetId}
        sheetName={selectedSheet?.sheet_name} preview={preview} startAtTop={previewWindow === 0}
        headerRow={headerRow} busy={!!busy} select={selectHeaderRow} />}
      <div className="extraction-action"><div><strong>Confirm your selection</strong><p>Extract a draft preview, then press Save Header to confirm it.</p></div><button className="btn btn-primary" disabled={!!busy || headerRow === null || !preview || !preview.rows.length || card?.header_status === 'rejected' || headerRow > preview.max_header_row} onClick={() => void extract()}>{headers.length ? 'Re-extract headers' : 'Extract Headers'}</button></div>
      {stale && <p className="alert alert-warning" role="status">Selection changed. Re-extract the headers before saving. Earlier mappings are available in Past Mappings.</p>}
      {!stale && headers.length > 0 && <><ExtractedHeaders headers={headers} /><p className="sampling-notice">{samplingNotice || 'Limited samples from the stored extraction.'}</p></>}
      <section className="mt-3" aria-label="Header review actions">
        {card?.sheet_type_required && card.header_status !== 'rejected' && <label className="d-block mb-3">Sheet type<select className="form-select" value={sheetType} disabled={!!busy} onChange={event => setSheetType(event.target.value)}><option value="">Select sheet type</option>{['DEMOGRAPHICS', 'ENROLLMENT', 'LOCATIONS', 'OTHER'].map(kind => <option key={kind}>{kind}</option>)}</select></label>}
        <div className="workspace-actions">
          <button className="btn btn-success" disabled={!!busy || !card || canMap || stale || !headers.length || card.header_status === 'rejected' || (card.sheet_type_required && !sheetType)} onClick={() => void confirmHeaders()}>Save Header</button>
          {card && (card.header_status === 'rejected'
            ? <button className="btn btn-outline-primary" disabled={!!busy} onClick={() => void reopenSheet()}>Reopen Sheet</button>
            : <button className="btn btn-outline-danger" disabled={!!busy} onClick={() => void rejectSheet()}>Reject Sheet</button>)}
        </div>
        {canMap && card && <div className="alert alert-success d-flex flex-wrap align-items-center gap-3 mt-3 mb-0">
          <span role="status">Headers saved. This sheet is ready for mapping.</span>
          <a className="btn btn-outline-primary" href={`${workspaceLink('mapping', fileId, sheetId, card.revision)}${card.mapping ? `&run=${card.mapping.run_id}` : ''}`}>Go to Mapping</a>
        </div>}
      </section>
    </>}
  </>;
}
