import { catalogueRequest } from './catalogueApi';
import { outputLabel } from './outputSchemaApi';
import type { OutputSchema } from './outputSchemaApi';

type Props = {
  schemas: OutputSchema[];
  busy: boolean;
  perform: (action: () => Promise<unknown>, success: string) => Promise<boolean>;
  onActivated: (identifier: string) => void;
};

export default function OutputVersionManager({ schemas, busy, perform, onActivated }: Props) {
  return <section className="note-card mb-4" aria-label="Output format">
    <h2>Output formats</h2>
    <details>
      <summary>Manage output versions</summary>
      <p className="mt-3">Each line of business has its own active version. Existing rosters keep the format they were uploaded with.</p>
      <ul className="list-group mb-3">{[...schemas].sort((a, b) => a.source_lob.localeCompare(b.source_lob) || b.version - a.version).map(schema =>
        <li className="list-group-item d-flex justify-content-between align-items-center flex-wrap gap-2" key={schema.output_schema_id}>
          <span>V{schema.version} · {outputLabel(schema)} · {schema.active ? 'Active' : 'Inactive'}</span>
          {!schema.active && <button className="btn btn-outline-primary btn-sm" disabled={busy} aria-label={`Make ${schema.source_lob} V${schema.version} active`} onClick={async () => {
            if (await perform(() => catalogueRequest(`output-schemas/${encodeURIComponent(schema.output_schema_id)}/activate`, { method: 'POST' }),
              `${outputLabel(schema)} is now active.`)) onActivated(schema.output_schema_id);
          }}>Make active</button>}
        </li>)}</ul>
    </details>
  </section>;
}
