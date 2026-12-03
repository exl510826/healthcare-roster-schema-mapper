import type { CanonicalColumn, LobTarget } from './api';

export type Alias = { alias_text: string; alias_type: 'alias' | 'abbreviation'; active: boolean };
export type ManagedColumn = CanonicalColumn & {
  business_definition: string; negative_keywords: string[]; example_values: string[];
  aliases: string[]; abbreviations: string[]; alias_records: Alias[]; valid_lob_target_ids: string[];
};
export type Version = { catalogue_version_id: string; version_number: number; snapshot_hash: string; change_summary: string; created_at: string; snapshot_json?: string };
export type CanonicalInput = Pick<ManagedColumn, 'canonical_id' | 'canonical_name' | 'description' | 'domain' | 'data_type' | 'business_definition' | 'negative_keywords' | 'example_values' | 'valid_lob_target_ids' | 'active' | 'alias_records' | 'default_lob_target_id' | 'field_type' | 'vector_target_template'>;
export type LobInput = Pick<LobTarget, 'lob_target_id' | 'lob_target_name' | 'lob' | 'entity' | 'state' | 'active'>;
export type CanonicalSaveInput = CanonicalInput & { lob_target?: LobInput };

export async function catalogueRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try { response = await fetch(`/api/${path}`, options); }
  catch { throw new Error('Cannot reach the backend. Check that the local application is running.'); }
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = payload?.detail;
    throw new Error(Array.isArray(detail) ? detail.map((error: { row?: number; field?: string; message?: string; msg?: string }) => `Row ${error.row ?? ''} ${error.field ?? ''}: ${error.message ?? error.msg}`).join('\n')
      : typeof detail === 'string' ? detail : response.status === 503 ? 'The database is unavailable. Check SQL Server, then try again.' : `Request failed (HTTP ${response.status}).`);
  }
  return payload as T;
}

export const saveCatalogue = (path: string, value: CanonicalSaveInput | LobInput, isNew: boolean) =>
  catalogueRequest<{ version: Version }>(path, { method: isNew ? 'POST' : 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) });

export async function downloadCatalogue(format: 'csv' | 'json', kind: 'canonical' | 'lob', outputSchemaId?: string) {
  const query = new URLSearchParams({ format, kind });
  if (outputSchemaId) query.set('output_schema_id', outputSchemaId);
  const response = await fetch(`/api/catalogue/export?${query}`);
  if (!response.ok) throw new Error('Export failed. Check the backend and retry.');
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a'); link.href = url; link.download = `catalogue-${kind}.${format}`;
  document.body.append(link); link.click(); link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
