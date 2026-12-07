import type { FileSplit } from './ingestionApi';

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
      return <li className="list-group-item" key={output.source_file_id}>
        <div className="fw-semibold text-break">{output.filename}</div>
        <p className="mb-2">
          {run.complexity} · {run.state === 'ready' ? 'Ready for header review' :
            run.state === 'held' ? 'Held for review' : 'Processing failed'}
        </p>
        {run.message && <p className="mb-2" role={run.state === 'failed' ? 'alert' : undefined}>{run.message}</p>}
        {!!output.ready_sheet_names?.length && <div className="text-break mb-2">
          <strong>Eligible sheets ({output.ready_sheet_names.length})</strong>
          <ul role="list" className="list-unstyled mb-0">{output.ready_sheet_names.map(name => <li key={name}>{name}</li>)}</ul>
        </div>}
        {run.header_version && <p className="small mb-2">
          Layout v{run.header_version} · {run.header_version_status === 'NEW' ? 'New layout' : 'Reused layout'}
        </p>}
        {run.transformed && <p className="small mb-2">Transformed workbook created</p>}
        {!!run.removed_sheets.length && <div className="mb-2">
          <strong>Removed sheets ({run.removed_sheets.length})</strong>
          <ul role="list" className="list-unstyled mb-0">{run.removed_sheets.map(sheet => <li key={sheet.sheet_name}>{sheet.sheet_name} · {sheet.reason}</li>)}</ul>
        </div>}
      </li>;
    })}
  </ul>
  </>;
}
