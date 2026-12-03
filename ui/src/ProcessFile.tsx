import { useEffect, useRef, useState } from 'react';
import { uploadRoster } from './ingestionApi';
import type { SourceFile } from './ingestionApi';
import { listOutputSchemas, type OutputSchema } from './outputSchemaApi';
import { workspaceLink } from './workspaceRoutes';

const medicaidDemographics = 'MEDICAID_PROVIDER_DEMOGRAPHICS_V';

export default function ProcessFile() {
  const [schemas, setSchemas] = useState<OutputSchema[] | null>(null);
  const [loadError, setLoadError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState(() => new URLSearchParams(window.location.hash.split('?')[1] || '').get('output') ?? window.localStorage.getItem('mapper.output'));
  const [progress, setProgress] = useState<number | null>(null);
  const [failure, setFailure] = useState('');
  const [uploaded, setUploaded] = useState<SourceFile | null>(null);
  const operation = useRef<AbortController | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const active = schemas?.filter(schema => schema.active);
  const defaultOutput = active?.filter(schema => schema.output_schema_id.startsWith(medicaidDemographics))
    .sort((a, b) => b.version - a.version)[0] ?? active?.[0];
  const output = selected === '' || active?.some(schema => schema.output_schema_id === selected)
    ? selected ?? '' : defaultOutput?.output_schema_id ?? '';

  useEffect(() => () => operation.current?.abort(), []);
  useEffect(() => {
    const controller = new AbortController();
    setLoadError('');
    listOutputSchemas(false, controller.signal).then(items => {
      if (!controller.signal.aborted) setSchemas(items);
    }).catch(() => {
      if (!controller.signal.aborted) setLoadError('Could not load output formats. Please try again.');
    });
    return () => controller.abort();
  }, [attempt]);

  async function upload(file?: File) {
    if (!file || operation.current || schemas === null) return;
    setFailure('');
    setUploaded(null);
    if (!file.size || !/\.(xlsx|csv)$/i.test(file.name)) {
      setFailure(!file.size ? `${file.name} is empty. Choose a roster containing headers and data.` : `${file.name} has an unsupported file type. Choose an Excel (.xlsx) or UTF-8 CSV file.`);
      if (input.current) input.current.value = '';
      return;
    }
    const controller = new AbortController();
    operation.current = controller;
    setProgress(0);
    try {
      const result = await uploadRoster(file, setProgress, controller.signal, output || undefined);
      if (!controller.signal.aborted) {
        window.localStorage.setItem('mapper.output', output);
        setUploaded(result);
      }
    } catch (error) {
      if (!controller.signal.aborted) setFailure(error instanceof Error ? error.message : 'Could not upload the file. Please try again.');
    } finally {
      operation.current = null;
      if (!controller.signal.aborted) {
        setProgress(null);
        if (input.current) input.current.value = '';
      }
    }
  }

  const uploading = progress !== null;
  const disabled = schemas === null || uploading;
  return <div className="process-file">
    <h1>Process a File</h1>
    <div className="process-steps">
      <section className="note-card process-step" aria-labelledby="output-format-title">
        <h2 id="output-format-title">Choose Output Format</h2>
        <p id="output-format-help">Choose the set of standard columns you want your file mapped to.</p>
        <select className="form-select" aria-label="Output format" aria-describedby="output-format-help" value={output} disabled={disabled} onChange={event => {
          setSelected(event.target.value);
          window.localStorage.setItem('mapper.output', event.target.value);
        }}>
          <option value="">Legacy catalogue</option>
          {active?.map(schema => <option key={schema.output_schema_id} value={schema.output_schema_id}>
            {schema.output_schema_id.startsWith(medicaidDemographics) ? `Medicaid Demographics V${schema.version}` : schema.schema_name}
          </option>)}
        </select>
        {schemas === null && !loadError && <p className="mt-2 mb-0" role="status">Loading output formats…</p>}
        {loadError && <div className="alert alert-warning mt-3 mb-0" role="alert">{loadError} <button className="btn btn-outline-primary btn-sm" onClick={() => setAttempt(value => value + 1)}>Try again</button></div>}
      </section>
      <div className="process-step-arrow" aria-hidden="true">↓</div>
      <section className="note-card process-step" aria-labelledby="select-file-title">
        <h2 id="select-file-title">Select a File to Map</h2>
        <p id="select-file-help">Choose the Excel (.xlsx) or CSV file you want to map. After it uploads, review the column headings.</p>
        <label className={`btn btn-primary upload-picker ${disabled ? 'disabled' : ''}`}>
          Choose file<input ref={input} className="visually-hidden" aria-label="Roster file" aria-describedby="select-file-help" type="file" accept=".xlsx,.csv" disabled={disabled} onChange={event => void upload(event.target.files?.[0])} />
        </label>
        {uploading && <div className="operation-status mt-3" role="status">Uploading file… <progress max={100} value={progress} aria-label="Upload progress" /></div>}
        {failure && <div className="alert alert-danger mt-3 mb-0" role="alert">{failure}</div>}
        {uploaded && <div className="upload-result">
          <span role="status"><strong>{uploaded.original_filename}</strong> uploaded.</span>
          <div className="upload-result-actions">
            <a className="btn btn-primary" href={workspaceLink('headers', uploaded.source_file_id)}>Review uploaded headers</a>
            <a className="btn btn-outline-primary" href="#file-lifecycle">View File Lifecycle</a>
          </div>
        </div>}
      </section>
    </div>
  </div>;
}
