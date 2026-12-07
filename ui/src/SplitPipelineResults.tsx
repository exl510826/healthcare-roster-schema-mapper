import { useEffect, useState } from 'react';
import { getSplitPipeline, resumeSplitPipeline } from './ingestionApi';
import type { FileSplit, SplitPipelineSheet } from './ingestionApi';
import { workspaceLink } from './workspaceRoutes';

const confirmed = (sheet: SplitPipelineSheet) =>
  !!sheet.revision && sheet.confirmed_revision === sheet.revision && !sheet.rejected;
const active = (sheet: SplitPipelineSheet) => !sheet.rejected && (
  sheet.header_state === 'pending' || (confirmed(sheet) && (
    sheet.mapping_status === 'queued' || sheet.mapping_status === 'running'
    || (!sheet.mapping_status && !sheet.message)
  ))
);
const mappingLabels = {
  queued: 'Mapping queued', running: 'Mapping in progress', draft: 'Mapping draft ready',
  approved: 'Mapping approved', failed: 'Mapping needs attention',
};

export default function SplitPipelineResults({ split }: { split: FileSplit }) {
  const [sheets, setSheets] = useState<SplitPipelineSheet[] | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [resuming, setResuming] = useState(false);
  const splitId = split.split_id;

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function refresh() {
      try {
        const next = await getSplitPipeline(splitId, controller.signal);
        if (controller.signal.aborted) return;
        setSheets(next);
        setError('');
        if (next.some(active)) timer = setTimeout(refresh, 1800);
      } catch (failure) {
        if (!controller.signal.aborted) {
          setError(failure instanceof Error ? failure.message : 'Could not load sheet progress.');
          timer = setTimeout(refresh, 3000);
        }
      }
    }
    void refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [attempt, splitId]);

  async function resume() {
    setResuming(true);
    try {
      await resumeSplitPipeline(splitId);
      setAttempt(value => value + 1);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not resume sheet processing.');
    } finally {
      setResuming(false);
    }
  }

  return <section className="note-card process-step" aria-labelledby="sheet-pipeline-title">
    <h2 id="sheet-pipeline-title">Header Detection and Mapping</h2>
    {sheets === null && !error && <p role="status">Loading sheet progress…</p>}
    {error && <p role="alert">{error} <button className="btn btn-outline-primary btn-sm" onClick={() => setAttempt(value => value + 1)}>Refresh status</button></p>}
    {sheets && <>
      <p role="status" className="mb-2">
        {sheets.filter(sheet => ['draft', 'approved'].includes(sheet.mapping_status ?? '') && confirmed(sheet)).length} of {sheets.length} mapping runs complete
      </p>
      <ul className="list-group">
        {sheets.map(sheet => {
          const output = split.outputs.find(item => item.source_file_id === sheet.file_id);
          const saved = confirmed(sheet);
          const headerStatus = sheet.rejected ? 'Sheet rejected' : saved ? 'Headers saved'
            : sheet.header_state === 'pending' ? 'Header detection queued'
            : sheet.header_state === 'failed' ? 'Header detection needs attention' : 'Header review required';
          const mappingStatus = !saved ? 'Waiting for headers' : sheet.mapping_status
            ? mappingLabels[sheet.mapping_status] : sheet.message ? 'Mapping needs attention' : 'Waiting to start mapping';
          return <li className="list-group-item" key={sheet.sheet_id}>
            <div className="fw-semibold text-break">{sheet.sheet_name}</div>
            <small className="text-body-secondary text-break">{output?.filename}</small>
            <p className="mb-2">{headerStatus}{sheet.suggested_row !== null ? ` · Detected row ${sheet.suggested_row + 1}` : ''} · {mappingStatus}</p>
            {sheet.message && <p className="mb-2">{sheet.message}</p>}
            <div className="d-flex flex-wrap gap-2">
              <a className="btn btn-outline-primary btn-sm" href={workspaceLink('headers', sheet.file_id, sheet.sheet_id)}>Review headers</a>
              {saved && <a className="btn btn-primary btn-sm" href={`${workspaceLink('mapping', sheet.file_id, sheet.sheet_id, sheet.revision)}${sheet.run_id ? `&run=${sheet.run_id}` : ''}`}>Review mapping</a>}
            </div>
          </li>;
        })}
      </ul>
      {sheets.some(sheet => active(sheet) || sheet.header_state === 'failed' || (confirmed(sheet) && !!sheet.message))
        && <button className="btn btn-outline-primary btn-sm mt-3" disabled={resuming} onClick={() => void resume()}>Resume processing</button>}
    </>}
  </section>;
}
