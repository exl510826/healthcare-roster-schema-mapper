import type { FileSplit } from './ingestionApi';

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
          <ul role="list" className="list-unstyled mb-1">{output.sheet_names.map(name => <li key={name}>{name}</li>)}</ul>
          {!!split.control_sheets.length && <span>CONTROL sheets retained {split.control_sheets.join(', ')}</span>}
        </div>
      </li>)}
    </ul>
    {split.skipped_sheets.length > 0 && <div>
      <strong>Sheets excluded from mapping ({split.skipped_sheets.length})</strong>
      <ul role="list" className="list-unstyled mb-0 mt-2">
        {split.skipped_sheets.map(sheet => <li className="text-break" key={sheet.sheet_name}>
          {sheet.sheet_name} · {sheet.reason}
        </li>)}
      </ul>
    </div>}
  </>;
}
