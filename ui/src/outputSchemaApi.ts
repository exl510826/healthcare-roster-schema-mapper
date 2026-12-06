export type OutputSchema = { output_schema_id: string; source_lob: string; schema_name: string; version: number; active: boolean };
export type OutputColumn = { output_column_id: string; output_column_name: string; ordinal_position: number; data_type: string; standardized_col_name: string; domain: string; transformation_rule: string };
export type OutputSchemaDetails = OutputSchema & { columns: OutputColumn[] };
import { catalogueRequest } from './catalogueApi';

export const listOutputSchemas = (includeInactive = false, signal?: AbortSignal) =>
  catalogueRequest<OutputSchema[]>(`output-schemas${includeInactive ? '?include_inactive=true' : ''}`, { signal });

export const createOutputFormat = (source_lob: string, schema_name: string) => catalogueRequest<OutputSchema>('output-schemas', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ source_lob, schema_name }),
});

export function outputLabel(schema: OutputSchema) {
  if (schema.output_schema_id.startsWith('MEDICAID_PROVIDER_DEMOGRAPHICS_V')) return `Medicaid Demographics V${schema.version}`;
  return schema.schema_name.toUpperCase().includes(schema.source_lob) ? schema.schema_name : `${schema.source_lob} · ${schema.schema_name}`;
}

export function preferredOutput(schemas: OutputSchema[], selected?: string | null) {
  const active = schemas.filter(schema => schema.active);
  return active.find(schema => schema.output_schema_id === selected)
    ?? active.filter(schema => schema.source_lob === 'MEDICAID').sort((a, b) => b.version - a.version)[0]
    ?? active[0];
}
