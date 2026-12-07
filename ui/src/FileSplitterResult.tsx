import type { FileSplit } from './ingestionApi';
import { workspaceLink } from './workspaceRoutes';

export default function FileSplitterResult({ split }: { split: FileSplit }) {
  return <>
    <p role="status">
      {split.status === 'split'
        ? `Created ${split.outputs.length} workbook${split.outputs.length === 1 ? '' : 's'} from ${split.original_filename}.`
        : '1 file passed validation and continues without splitting.'}
    </p>
    <ul className="list-group mb-3">
      {split.outputs.map(output => <li className="list-group-item" key={output.source_file_id}>
        <div className="fw-semibold text-break">{output.filename}</div>
        {(output.change_type || output.entity_type) && <div className="text-body-secondary">
          {[output.change_type, output.entity_type].filter(Boolean).join(' · ')}
        </div>}
        <div className="text-break mb-2">
          <strong>Data sheets ({output.sheet_names.length})</strong>
          <ul className="mb-1">{output.sheet_names.map(name => <li key={name}>{name}</li>)}</ul>
          {!!split.control_sheets.length && <span>CONTROL sheets retained {split.control_sheets.join(', ')}</span>}
        </div>
        <div className="d-flex flex-wrap gap-2">
          {!output.complexity && <a className="btn btn-primary btn-sm" href={workspaceLink('headers', output.source_file_id)}>
            {split.status === 'split' ? 'Review headers' : 'Review uploaded headers'}
          </a>}
          <a className="btn btn-outline-primary btn-sm" href={`/api/files/splits/${split.split_id}/outputs/${output.source_file_id}/download`}>
            Download {split.status === 'split' ? 'workbook' : 'file'}
          </a>
        </div>
      </li>)}
    </ul>
    {split.skipped_sheets.length > 0 && <details className="mb-3">
      <summary>Sheets excluded from mapping ({split.skipped_sheets.length})</summary>
      <ul className="mb-0 mt-2">
        {split.skipped_sheets.map(sheet => <li className="text-break" key={sheet.sheet_name}>
          {sheet.sheet_name} · {sheet.reason}
        </li>)}
      </ul>
    </details>}
    <a className="btn btn-outline-primary" href="#file-lifecycle">View File Lifecycle</a>
  </>;
}
