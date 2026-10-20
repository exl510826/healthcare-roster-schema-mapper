export type ExtractionState = { state: 'pending' | 'extracted'; sheet_id: string | null; sheet_name: string | null; revision: number; header_row: number | null; header_count: number; mapping_enabled: boolean; reason: string | null };
export type StoredFile = Pick<SourceFile, 'source_file_id' | 'original_filename' | 'file_type' | 'status' | 'output_schema_id' | 'source_lob'> & { extraction: ExtractionState };
export type SourceSheet = {
  source_sheet_id: string; sheet_name: string; sheet_index: number;
  selected_header_row: number | null; is_selected: boolean; current_extraction_revision?: number;
};
export type SourceFile = {
  source_file_id: string; original_filename: string; file_type: 'xlsx' | 'csv';
  file_size_bytes: number; file_hash: string; status: string; sheets: SourceSheet[]; extraction?: ExtractionState;
  source_lob?: string | null; output_schema_id?: string | null; output_schema_version?: number; lob?: string | null; state?: string | null; roster_id?: string | null;
  provider_name?: string | null; source_datetime?: string | null; filename_parse_status?: string;
};
export type SourceHeader = {
  source_header_id: string; source_sheet_id: string; column_index: number; column_letter: string;
  raw_header: string; normalized_header: string; inferred_data_type: string;
  sample_values: string[]; neighbor_headers: { left: string | null; right: string | null };
};
export type Preview = {
  suggestion_source?: string;
  scoring_version?: string; label_version?: string;
  suggested_header_row: number | null; detection_status: 'confident' | 'ambiguous' | 'no_candidate';
  candidate_scores: { row_index: number; score: number; reasons?: string[]; components?: Record<string, number> }[];
  rows: { row_index: number; values: string[] }[]; available_rows: number;
  max_header_row: number; column_count: number; preview_max_columns: number; rows_truncated: boolean;
};
export type Extraction = { header_row: number; headers: SourceHeader[]; sampling_truncated: boolean; sampling_notice: string; extraction?: ExtractionState };

function errorMessage(status: number, payload: unknown): string {
  const detail = (payload as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string') return detail;
  if (status === 413) return 'The file exceeds the configured upload size limit. Choose a smaller file.';
  if (status === 422) return 'Check the file and header row, then try again.';
  return `The request failed (HTTP ${status}). Check the local application and try again.`;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try { response = await fetch(`/api/files${path ? (path.startsWith('?') ? path : `/${path}`) : ''}`, options); }
  catch (error) {
    if (options.signal?.aborted) throw error;
    throw new Error('Cannot reach the backend. Check that the local application is running.');
  }
  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    throw Object.assign(new Error(errorMessage(response.status, payload)), { status: response.status });
  }
  return response.json() as Promise<T>;
}

export function uploadRoster(file: File, onProgress: (percent: number) => void, signal: AbortSignal, outputSchemaId?: string): Promise<SourceFile> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const abort = () => xhr.abort();
    const cleanup = () => signal.removeEventListener('abort', abort);
    if (signal.aborted) { reject(new DOMException('Aborted', 'AbortError')); return; }
    signal.addEventListener('abort', abort, { once: true });
    xhr.open('POST', '/api/files');
    xhr.responseType = 'json';
    xhr.upload.onprogress = event => { if (event.lengthComputable) onProgress(Math.round(event.loaded / event.total * 100)); };
    xhr.onload = () => {
      cleanup();
      if (xhr.status >= 200 && xhr.status < 300) resolve(xhr.response as SourceFile);
      else reject(Object.assign(new Error(errorMessage(xhr.status, xhr.response)), { status: xhr.status }));
    };
    xhr.onerror = () => { cleanup(); reject(new Error('Upload failed. Check that the backend is running, then try again.')); };
    xhr.onabort = () => { cleanup(); reject(new DOMException('Aborted', 'AbortError')); };
    const form = new FormData(); form.append('file', file); if (outputSchemaId) form.append('output_schema_id', outputSchemaId); xhr.send(form);
  });
}

export const getFile = (id: string, signal?: AbortSignal) => request<SourceFile>(encodeURIComponent(id), { signal });
export const listFiles = (schema?: string, signal?: AbortSignal, offset = 0) => request<StoredFile[]>(`?${new URLSearchParams({ ...(schema !== undefined ? { output_schema_id: schema } : {}), offset: String(offset) })}`, { signal });
const sheetPath = (fileId: string, sheetId: string) => `${encodeURIComponent(fileId)}/sheets/${encodeURIComponent(sheetId)}`;
export const getPreview = (fileId: string, sheetId: string, row: number | null, signal?: AbortSignal) =>
  request<Preview>(`${sheetPath(fileId, sheetId)}/preview${row === null ? '' : `?row=${row}`}`, { signal });
export const getHeaders = (fileId: string, sheetId: string, signal?: AbortSignal) =>
  request<SourceHeader[]>(`${sheetPath(fileId, sheetId)}/headers`, { signal });
export const extractRoster = (fileId: string, sheetId: string, row: number, signal?: AbortSignal, discardMappings = false, expectedRevision?: number) =>
  request<Extraction>(`${sheetPath(fileId, sheetId)}/extract`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ header_row: row, ...(expectedRevision !== undefined ? { expected_revision: expectedRevision } : {}), ...(discardMappings ? { confirm_reextraction: true } : {}) }), signal,
  });
