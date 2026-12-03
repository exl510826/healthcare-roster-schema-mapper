export type OutputSchema = { output_schema_id: string; source_lob: string; schema_name: string; version: number; active: boolean };
export type OutputColumn = { output_column_id: string; output_column_name: string; ordinal_position: number; data_type: string; standardized_col_name: string; domain: string; transformation_rule: string };
export type OutputSchemaDetails = OutputSchema & { columns: OutputColumn[] };
import { catalogueRequest } from './catalogueApi';

export const listOutputSchemas = (includeInactive = false, signal?: AbortSignal) =>
  catalogueRequest<OutputSchema[]>(`output-schemas${includeInactive ? '?include_inactive=true' : ''}`, { signal });
