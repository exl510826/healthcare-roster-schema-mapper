import { useEffect, useState } from 'react';
import ManualMapping from './ManualMapping';
import { getFile } from './ingestionApi';
import type { SourceFile } from './ingestionApi';
import { workspaceLink } from './workspaceRoutes';

export default function ManualMappingPage({ fileId, sheetId, revision, onDirtyChange }: {
  fileId: string; sheetId: string; revision: number; onDirtyChange: (dirty: boolean) => void;
}) {
  const [file, setFile] = useState<SourceFile | null>(null);
  const [error, setError] = useState('');
  const [checking, setChecking] = useState(true);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController(); setChecking(true);
    getFile(fileId, controller.signal).then(value => {
      if (controller.signal.aborted) return;
      const state = value.extraction;
      if (!state?.mapping_enabled || state.sheet_id !== sheetId || state.revision !== revision) {
        setError('Extraction changed or is not ready. Open Header Detection before mapping.'); return;
      }
      window.localStorage.setItem('mapper.output', value.output_schema_id || '');
      setFile(value); setError('');
    }).catch(e => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Cannot verify extraction. Retry.'); })
      .finally(() => { if (!controller.signal.aborted) setChecking(false); });
    return () => controller.abort();
  }, [fileId, sheetId, revision, attempt]);
  useEffect(() => {
    const refresh = () => setAttempt(x => x + 1);
    const visible = () => { if (document.visibilityState === 'visible') refresh(); };
    window.addEventListener('focus', refresh); document.addEventListener('visibilitychange', visible);
    return () => { window.removeEventListener('focus', refresh); document.removeEventListener('visibilitychange', visible); };
  }, []);
  return <>
    <a className="btn btn-outline-primary mb-3" href={workspaceLink()}>Back to Mapping Workspace</a>
    <a className="btn btn-outline-primary mb-3 ms-2" href={workspaceLink('headers', fileId, sheetId)}>View Headers</a>
    <div className="eyebrow">MANUAL MAPPING</div><h1>Manual Mapping</h1>
    {checking && <p role="status">Verifying current extraction…</p>}
    {error && <div className="alert alert-warning" role="alert"><p>{error}</p><a className="btn btn-outline-primary" href={workspaceLink('headers', fileId, sheetId)}>Header Detection</a><button className="btn btn-outline-primary ms-2" onClick={() => setAttempt(x => x + 1)}>Retry verification</button></div>}
    {file && <><section className="file-summary"><div><strong>{file.original_filename}</strong><p>Sheet: {file.extraction?.sheet_name} · Extraction: Successful · Revision: {revision}</p><p>LOB Output: {file.output_schema_id || 'Legacy catalogue'} · Source LOB: {file.source_lob || file.lob || 'Not parsed'}</p></div></section>
      <fieldset disabled={!!error || checking}><ManualMapping fileId={fileId} sheetId={sheetId} onDirtyChange={onDirtyChange} /></fieldset></>}
  </>;
}
