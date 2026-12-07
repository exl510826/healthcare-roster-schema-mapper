import type { FileSplit } from './ingestionApi';
import { workspaceLink } from './workspaceRoutes';

export default function ComplexityResult({ split }: { split: FileSplit }) {
  const counts = { ready: 0, held: 0, failed: 0 };
  for (const output of split.outputs) {
    if (output.complexity) counts[output.complexity.state]++;
  }
  return <>
  <p role="status">{counts.ready} ready for header review · {counts.held} held · {counts.failed} failed</p>
  <ul className="list-group">
    {split.outputs.map(output => {
      const run = output.complexity;
      if (!run) return null;
      const artifact = `/api/files/splits/${split.split_id}/outputs/${output.source_file_id}/complexity`;
      return <li className="list-group-item" key={output.source_file_id}>
        <div className="fw-semibold text-break">{output.filename}</div>
        <p className="mb-2">
          {run.complexity} · {run.state === 'ready' ? 'Ready for header review' :
            run.state === 'held' ? 'Held for review' : 'Processing failed'}
        </p>
        {run.message && <p className="mb-2" role={run.state === 'failed' ? 'alert' : undefined}>{run.message}</p>}
        {!!output.ready_sheet_names?.length && <div className="text-break mb-2">
          <strong>Eligible sheets ({output.ready_sheet_names.length})</strong>
          <ul className="mb-0">{output.ready_sheet_names.map(name => <li key={name}>{name}</li>)}</ul>
        </div>}
        {run.header_version && <p className="small mb-2">
          Layout v{run.header_version} · {run.header_version_status === 'NEW' ? 'New layout' : 'Reused layout'}
        </p>}
        {!!run.removed_sheets.length && <details className="mb-2">
          <summary>Removed sheets ({run.removed_sheets.length})</summary>
          <ul>{run.removed_sheets.map(sheet => <li key={sheet.sheet_name}>{sheet.sheet_name} · {sheet.reason}</li>)}</ul>
        </details>}
        <div className="d-flex flex-wrap gap-2">
          {run.state === 'ready' && <>
            {!split.sheet_pipeline && <a className="btn btn-primary btn-sm" href={workspaceLink('headers', output.source_file_id)}>
              {split.status === 'split' ? 'Review headers' : 'Review uploaded headers'}
            </a>}
            <a className="btn btn-outline-primary btn-sm" href={`${artifact}/prepared`}>Download prepared file</a>
          </>}
          {run.transformed && <a className="btn btn-outline-primary btn-sm" href={`${artifact}/transformed`}>Download transformed workbook</a>}
          {run.header_version && <a className="btn btn-outline-primary btn-sm" href={`${artifact}/header`}>
            Download layout v{run.header_version} JSON
          </a>}
        </div>
      </li>;
    })}
  </ul>
  </>;
}
