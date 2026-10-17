import { useApi } from './useApi';
import type { OutputSchemaDetails } from './outputSchemaApi';

export default function OutputSchemaSettings() {
  const { result, retry } = useApi<OutputSchemaDetails>('output-schemas/MEDICAID_PROVIDER_DEMOGRAPHICS_V1');
  return <section className="note-card mb-4" aria-label="Output schema">
    <h2>Medicaid Provider Demographics V1</h2>
    <p>Source LOB is business context. LOB Target is the exact final output column. Domain is separate metadata. Each canonical has one configured default target.</p>
    {result.state === 'loading' && <p role="status">Loading output schema…</p>}
    {result.state === 'error' && <p role="alert">{result.message} <button className="btn btn-link" onClick={retry}>Retry schema</button></p>}
    {result.state === 'success' && <><p>Source LOB: <strong>{result.data.source_lob}</strong> · Version {result.data.version} · {result.data.columns.length} output columns</p>
      <div className="table-responsive"><table className="table table-sm"><thead><tr><th>Standardized Col</th><th>LOB Target</th><th>Type</th><th>Domain</th><th>Transformation</th></tr></thead><tbody>{result.data.columns.map(column => <tr key={column.output_column_id}><td>{column.standardized_col_name}</td><td><strong>{column.output_column_name}</strong></td><td>{column.data_type}</td><td>{column.domain}</td><td>{column.transformation_rule}</td></tr>)}</tbody></table></div></>}
  </section>;
}
