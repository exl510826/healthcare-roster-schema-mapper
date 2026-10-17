export type OutputSchema = { output_schema_id: string; source_lob: string; schema_name: string; version: number; active: boolean };
export type OutputColumn = { output_column_id: string; output_column_name: string; ordinal_position: number; data_type: string; standardized_col_name: string; domain: string; transformation_rule: string };
export type OutputSchemaDetails = OutputSchema & { columns: OutputColumn[] };
export async function listOutputSchemas(): Promise<OutputSchema[]> {
  const response = await fetch('/api/output-schemas');
  if (!response.ok) throw new Error('Cannot load output schemas. Check the local backend.');
  return response.json();
}
