export type CanonicalColumn = {
  canonical_id: string; canonical_name: string; description: string; domain: string;
  field_type?: 'scalar' | 'vector'; vector_target_template?: string | null;
  data_type: string; active: boolean; is_synthetic: boolean; created_at: string; updated_at: string;
  default_lob_target_id?: string | null; allowed_lob_target_ids?: string[]; lob_default_warning?: string | null;
};
export type LobTarget = {
  vector_canonical_id?: string | null; vector_occurrence?: number | null;
  output_schema_id?: string | null; ordinal_position?: number | null; output_data_type?: string | null;
  lob_target_id: string; lob_target_name: string; lob: string;
  entity: string | null; state: string | null; active: boolean; is_synthetic: boolean;
  created_at: string; updated_at: string;
};
export type Health = { status: string; database: string; version: string };

export async function fetchApi<T>(path: string, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, { signal });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new Error('Cannot reach the backend. Check that the local application is running.');
  }
  if (!response.ok) {
    throw new Error(response.status === 503
      ? 'The database is unavailable. Check SQL Server and the local setup, then try again.'
      : `The request could not be completed (HTTP ${response.status}). Please try again.`);
  }
  return response.json() as Promise<T>;
}
