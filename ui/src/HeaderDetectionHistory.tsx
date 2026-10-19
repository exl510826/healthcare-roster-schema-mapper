import { useEffect, useRef, useState } from 'react';
import { listOutputSchemas } from './outputSchemaApi';
import type { OutputSchema } from './outputSchemaApi';
import { uploadRoster } from './ingestionApi';
import { listSheetCards, headerAction, downloadUrl, workflowPath } from './sheetWorkflowApi';
import type { SheetCard } from './sheetWorkflowApi';
import { workspaceLink } from './workspaceRoutes';
const problem = (e: unknown) => e instanceof Error ? e.message : 'Request failed. Please retry.';
export default function HeaderDetectionHistory() {
  const [schemas, setSchemas] = useState<OutputSchema[]>([]);
  const [output, setOutput] = useState<string | null>(null);
  const [files, setFiles] = useState<SheetCard[]>([]);
  const [busy, setBusy] = useState('Loading output definitions…');
  const [error, setError] = useState('');
  const [failure, setFailure] = useState<{ name: string; reason: string; rejected: boolean } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [offset, setOffset] = useState(0);
  const [more, setMore] = useState(false);
  const [progress, setProgress] = useState(0);
  const [search, setSearch] = useState(''); const [status, setStatus] = useState('all');
  const input = useRef<HTMLInputElement>(null);
  const uploadLock = useRef(false);
  const mounted = useRef(true);
  const operation = useRef<AbortController | null>(null);
  useEffect(() => {
    mounted.current = true;
    listOutputSchemas().then(items => {
      if (!mounted.current) return;
      setSchemas(items);
      const selected = new URLSearchParams(window.location.hash.split('?')[1] || '').get('output') ?? window.localStorage.getItem('mapper.output');
      setOutput(selected !== null && (selected === '' || items.some(s => s.output_schema_id === selected)) ? selected : items.find(s => s.output_schema_id === 'MEDICAID_PROVIDER_DEMOGRAPHICS_V1')?.output_schema_id ?? '');
    }).catch(e => { if (mounted.current) { setError(problem(e)); setBusy(''); } });
    return () => { mounted.current = false; operation.current?.abort(); };
  }, []);
  useEffect(() => {
    if (output === null) return;
    const controller = new AbortController(); setBusy('Loading uploaded files…'); setError('');
    listSheetCards(output, offset, controller.signal).then(result => {
      if (!controller.signal.aborted) { setFiles(result.cards); setMore(result.has_more); }
    }).catch(e => { if (!controller.signal.aborted) setError(problem(e)); }).finally(() => { if (!controller.signal.aborted) setBusy(''); });
    return () => controller.abort();
  }, [output, offset, attempt]);
  useEffect(() => {
    const refresh = () => { if (!uploadLock.current) setAttempt(x => x + 1); };
    const visible = () => { if (document.visibilityState === 'visible') refresh(); };
    window.addEventListener('focus', refresh); document.addEventListener('visibilitychange', visible);
    return () => { window.removeEventListener('focus', refresh); document.removeEventListener('visibilitychange', visible); };
  }, []);
  async function upload(file?: File) {
    if (!file || uploadLock.current || output === null) return;
    setFailure(null); setError('');
    if (!/\.(xlsx|csv)$/i.test(file.name) || !file.size) {
      setFailure({ name: file.name, reason: !file.size ? 'File is empty. Choose a roster containing headers and data.' : 'Unsupported file type. Choose an .xlsx or UTF-8 .csv file.', rejected: true });
      if (input.current) input.current.value = ''; return;
    }
    uploadLock.current = true;
    const controller = new AbortController(); operation.current = controller;
    setBusy('Uploading file…'); setProgress(0);
    try {
      await uploadRoster(file, value => { if (mounted.current) setProgress(value); }, controller.signal, output || undefined);
      if (mounted.current) { setOffset(0); setAttempt(x => x + 1); }
    } catch (e) {
      if (!controller.signal.aborted) setFailure({ name: file.name, reason: problem(e), rejected: [413, 415, 422].includes(Number((e as { status?: number }).status)) });
    } finally {
      uploadLock.current = false;
      if (mounted.current) { setBusy(''); if (input.current) input.current.value = ''; }
    }
  }
  return <>
    <div className="eyebrow">HEADER REVIEW</div><h1>Header Detection History</h1>
    <p className="page-intro">Upload a workbook, review each sheet’s headers, and save the confirmed header row. Previously confirmed headers are reused for an identical file.</p>
    <section className="note-card workspace-controls" aria-label="Output context and upload">
      <label htmlFor="lob-output">LOB Output<select id="lob-output" className="form-select" disabled={output === null || !!busy} value={output ?? ''} onChange={e => { setOutput(e.target.value); window.localStorage.setItem('mapper.output', e.target.value); setOffset(0); setFiles([]); setFailure(null); window.history.replaceState(null, '', `#header-history?output=${encodeURIComponent(e.target.value)}`); }}>
        <option value="">Legacy catalogue (no output schema)</option>{schemas.map(schema => <option key={schema.output_schema_id} value={schema.output_schema_id}>{schema.source_lob} — {schema.schema_name} · v{schema.version}</option>)}
      </select></label>
      <label className={`btn btn-primary ${busy || output === null ? 'disabled' : ''}`}>Upload File<input ref={input} className="visually-hidden" aria-label="Roster file" type="file" accept=".xlsx,.csv" disabled={!!busy || output === null} onChange={e => void upload(e.target.files?.[0])} /></label>
      <p className="small mb-0">Output selection applies to new uploads and filters these cards. Source LOB remains part of each file's context.</p>
    </section>
    {busy && <p role="status" className="operation-status">{busy}{uploadLock.current && <progress max={100} value={progress} aria-label="Upload progress" />}</p>}
    {error && <div className="alert alert-danger" role="alert">{error}<button className="btn btn-outline-danger ms-2" onClick={() => output === null ? window.location.reload() : setAttempt(x => x + 1)}>Retry</button></div>}
    {failure && <section className="roster-card roster-failure" role="alert" aria-label="Unstored upload attempt"><h2>{failure.name}</h2><span className="extraction-status extraction-rejected">{failure.rejected ? '✕ File Rejected' : '⚠ Upload Failed — Retry'}</span><p>{failure.reason}</p><p className="small">This failed attempt was not confirmed as a stored file. Refresh before retrying if the response was lost.</p><button className="btn btn-outline-danger" onClick={() => input.current?.click()}>Review / Retry</button></section>}
    <div className="panel-heading mt-4"><h2>Uploaded Files</h2><button className="btn btn-outline-primary" disabled={!!busy} onClick={() => setAttempt(x => x + 1)}>Refresh files</button></div>
    <div className="mapping-filters mb-3"><label>Search sheets<input className="form-control" value={search} onChange={e => setSearch(e.target.value)} /></label><label>Header status<select className="form-select" value={status} onChange={e => setStatus(e.target.value)}><option value="all">All statuses</option>{['pending', 'extracted_unconfirmed', 'headers_saved', 'rejected'].map(s => <option key={s}>{s}</option>)}</select></label></div>
    <div className="roster-cards">{files.filter(file => `${file.display_filename} ${file.sheet_name} ${file.parent_filename}`.toLowerCase().includes(search.toLowerCase()) && (status === 'all' || file.header_status === status)).map(file => <article key={file.source_sheet_id} className="roster-card" aria-label={`Sheet ${file.sheet_name}`}>
      <h3 title={file.display_filename}>{file.display_filename}</h3><p className="small text-secondary">Parent workbook: {file.parent_filename}<br />Sheet: {file.sheet_name} · Sheet ID: {file.source_sheet_id}</p>
      <span className={`extraction-status extraction-${file.header_status === 'headers_saved' ? 'extracted' : file.header_status === 'rejected' ? 'rejected' : 'pending'}`} role="status">{file.header_status === 'headers_saved' ? '✓ Headers Saved' : file.header_status === 'rejected' ? '✕ Sheet Rejected' : file.header_status === 'extracted_unconfirmed' ? '◷ Awaiting Save Header' : '◷ Headers Pending'}</span>
      <p>Header revision H{file.revision} · {file.header_count} headers · {file.header_row !== null ? `Header row ${file.header_row + 1}` : 'Header row not selected'}</p>
      {file.header_reuse && <p className="text-success">✓ Confirmed headers reused from an identical file. No new detection was needed.</p>}
      {file.rejection_reason && <p>Reason: {file.rejection_reason}</p>}{file.sheet_type_required && <p>Choose a sheet type in Header Detection before saving.</p>}
      <div className="workspace-actions"><a className="btn btn-outline-primary" href={workspaceLink('headers', file.source_file_id, file.source_sheet_id)}>{file.header_status === 'headers_saved' ? 'View / Edit Headers' : 'Header Detection'}</a>
        {file.header_status === 'rejected' && <button className="btn btn-outline-danger" disabled={!!busy} onClick={async () => { const reason = window.prompt('Reason for reopening this sheet'); if (!reason?.trim()) return; setBusy('Reopening sheet…'); try { await headerAction(file, 'reopen', { reason }); setAttempt(x => x + 1); } catch (e) { setError(problem(e)); } finally { setBusy(''); } }}>Reopen / Edit</button>}
        {file.header_status === 'headers_saved' && <>{(['xlsx', 'json'] as const).map(format => <a key={format} className="btn btn-outline-primary" href={downloadUrl(`${workflowPath(file.source_file_id, file.source_sheet_id)}/headers-export?revision=${file.revision}&format=${format}`)} download>Headers {format === 'xlsx' ? 'Excel' : 'JSON'}</a>)}</>}
      </div>
    </article>)}</div>
    {!busy && !error && !files.length && <p className="note-card">No uploaded files in this output context. Upload an .xlsx or UTF-8 .csv to begin.</p>}
    <div className="workspace-actions mt-3"><button className="btn btn-outline-primary" disabled={!!busy || !offset} onClick={() => setOffset(x => Math.max(0, x - 50))}>Previous files</button><span>Showing up to 50 files · page {offset / 50 + 1}</span><button className="btn btn-outline-primary" disabled={!!busy || !more} onClick={() => setOffset(x => x + 50)}>More files</button></div>
  </>;
}
