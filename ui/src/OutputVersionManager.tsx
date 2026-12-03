import { catalogueRequest } from './catalogueApi';
import type { OutputSchema } from './outputSchemaApi';

type Props = {
  schemas: OutputSchema[];
  busy: boolean;
  perform: (action: () => Promise<unknown>, success: string) => Promise<boolean>;
  onActivated: () => void;
};

export default function OutputVersionManager({ schemas, busy, perform, onActivated }: Props) {
  const active = schemas.find(schema => schema.active);

  return <section className="note-card mb-4" aria-label="Output format">
    <h2>Output format</h2>
    {active && <p><strong>Active version · V{active.version}</strong> · {active.schema_name}</p>}
    <details>
      <summary>Manage output versions</summary>
      <p className="mt-3">New rosters use the active version. Existing rosters keep the version they were uploaded with.</p>
      <ul className="list-group mb-3">{[...schemas].sort((a, b) => b.version - a.version).map(schema =>
        <li className="list-group-item d-flex justify-content-between align-items-center flex-wrap gap-2" key={schema.output_schema_id}>
          <span>V{schema.version} · {schema.schema_name} · {schema.active ? 'Active' : 'Inactive'}</span>
          {!schema.active && <button className="btn btn-outline-primary btn-sm" disabled={busy} aria-label={`Make V${schema.version} active`} onClick={async () => {
            if (await perform(() => catalogueRequest(`output-schemas/${encodeURIComponent(schema.output_schema_id)}/activate`, { method: 'POST' }),
              `V${schema.version} is now the active output format.`)) onActivated();
          }}>Make active</button>}
        </li>)}</ul>
    </details>
  </section>;
}
