import { useEffect, useRef, useState } from 'react';
import { listOutputSchemas } from './outputSchemaApi';
import type { OutputSchema } from './outputSchemaApi';
import { listFiles, uploadRoster } from './ingestionApi';
import type { StoredFile } from './ingestionApi';
import { workspaceLink } from './workspaceRoutes';
const problem = (e: unknown) => e instanceof Error ? e.message : 'Request failed. Please retry.';
export default function MappingWorkspace() {
  const [schemas, setSchemas] = useState<OutputSchema[]>([]);
  const [output, setOutput] = useState<string | null>(null);
  const [files, setFiles] = useState<StoredFile[]>([]);
  const [busy, setBusy] = useState('Loading output definitions…');
  const [error, setError] = useState('');
  const [failure, setFailure] = useState<{ name: string; reason: string; rejected: boolean } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [offset, setOffset] = useState(0);
  const [more, setMore] = useState(false);
  const [progress, setProgress] = useState(0);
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
    listFiles(output, controller.signal, offset).then(items => {
      if (!controller.signal.aborted) { setFiles(items.map(file => ({ ...file, extraction: file.extraction ?? { state: 'pending', sheet_id: null, sheet_name: null, revision: 0, header_row: null, header_count: 0, mapping_enabled: false, reason: 'Verify this file in Header Detection.' } }))); setMore(items.length === 50); }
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
    <div className="eyebrow">ROSTER WORKSPACE</div><h1>Mapping Workspace</h1>
    <p className="page-intro">Choose an output definition, upload a file, then detect its headers before mapping.</p>
    <section className="note-card workspace-controls" aria-label="Output context and upload">
      <label htmlFor="lob-output">LOB Output<select id="lob-output" className="form-select" disabled={output === null || !!busy} value={output ?? ''} onChange={e => { setOutput(e.target.value); window.localStorage.setItem('mapper.output', e.target.value); setOffset(0); setFiles([]); setFailure(null); window.history.replaceState(null, '', workspaceLink('', '', '', undefined, undefined, e.target.value)); }}>
        <option value="">Legacy catalogue (no output schema)</option>{schemas.map(schema => <option key={schema.output_schema_id} value={schema.output_schema_id}>{schema.source_lob} — {schema.schema_name} · v{schema.version}</option>)}
      </select></label>
      <label className={`btn btn-primary ${busy || output === null ? 'disabled' : ''}`}>Upload File<input ref={input} className="visually-hidden" aria-label="Roster file" type="file" accept=".xlsx,.csv" disabled={!!busy || output === null} onChange={e => void upload(e.target.files?.[0])} /></label>
      <p className="small mb-0">Output selection applies to new uploads and filters these cards. Source LOB remains part of each file's context.</p>
    </section>
    {busy && <p role="status" className="operation-status">{busy}{uploadLock.current && <progress max={100} value={progress} aria-label="Upload progress" />}</p>}
    {error && <div className="alert alert-danger" role="alert">{error}<button className="btn btn-outline-danger ms-2" onClick={() => output === null ? window.location.reload() : setAttempt(x => x + 1)}>Retry</button></div>}
    {failure && <section className="roster-card roster-failure" role="alert" aria-label="Unstored upload attempt"><h2>{failure.name}</h2><span className="extraction-status extraction-rejected">{failure.rejected ? '✕ File Rejected' : '⚠ Upload Failed — Retry'}</span><p>{failure.reason}</p><p className="small">This failed attempt was not confirmed as a stored file. Refresh before retrying if the response was lost.</p><button className="btn btn-outline-danger" onClick={() => input.current?.click()}>Review / Retry</button><button disabled className="btn btn-outline-secondary ms-2">Manual Mapping</button></section>}
    <div className="panel-heading mt-4"><h2>Uploaded Files</h2><button className="btn btn-outline-primary" disabled={!!busy} onClick={() => setAttempt(x => x + 1)}>Refresh files</button></div>
    <div className="roster-cards">{files.map(file => <article key={file.source_file_id} className="roster-card" aria-label={`Uploaded file ${file.source_file_id}`}>
      <h3 title={file.original_filename}>{file.original_filename}</h3><p className="small text-secondary">File ID: {file.source_file_id} · Source LOB: {file.source_lob || 'Not parsed'}</p>
      <span className={`extraction-status extraction-${file.extraction.mapping_enabled ? 'extracted' : 'pending'}`} role="status">{file.extraction.mapping_enabled ? '✓ Header Extracted' : '◷ Pending'}</span>
      <p>{file.extraction.mapping_enabled ? `Worksheet: ${file.extraction.sheet_name} · Headers: ${file.extraction.header_count} · Revision: ${file.extraction.revision}` : file.extraction.reason}</p>
      <div className="workspace-actions"><a className="btn btn-outline-primary" href={workspaceLink('headers', file.source_file_id, file.extraction.sheet_id || '')}>{file.extraction.mapping_enabled ? 'View Headers' : 'Header Detection'}</a>
        {file.extraction.mapping_enabled ? <a className="btn btn-primary" href={workspaceLink('mapping', file.source_file_id, file.extraction.sheet_id!, file.extraction.revision)}>Manual Mapping</a> : <><button className="btn btn-primary" disabled aria-describedby={`pending-${file.source_file_id}`}>Manual Mapping</button><small id={`pending-${file.source_file_id}`}>Extract headers successfully before mapping.</small></>}
      </div>
    </article>)}</div>
    {!busy && !error && !files.length && <p className="note-card">No uploaded files in this output context. Upload an .xlsx or UTF-8 .csv to begin.</p>}
    <div className="workspace-actions mt-3"><button className="btn btn-outline-primary" disabled={!!busy || !offset} onClick={() => setOffset(x => Math.max(0, x - 50))}>Previous files</button><span>Showing up to 50 files · page {offset / 50 + 1}</span><button className="btn btn-outline-primary" disabled={!!busy || !more} onClick={() => setOffset(x => x + 50)}>More files</button></div>
  </>;
}
