import { useEffect, useRef, useState } from 'react';
import ComplexityResult from './ComplexityResult';
import FileSplitterResult from './FileSplitterResult';
import SplitPipelineResults from './SplitPipelineResults';
import { getSplit, uploadRoster } from './ingestionApi';
import type { FileSplit, SourceFile } from './ingestionApi';
import { listOutputSchemas, outputLabel, preferredOutput, type OutputSchema } from './outputSchemaApi';
import { workspaceLink } from './workspaceRoutes';

export default function ProcessFile() {
  const [schemas, setSchemas] = useState<OutputSchema[] | null>(null);
  const [loadError, setLoadError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState(() => new URLSearchParams(window.location.hash.split('?')[1] || '').get('output') ?? window.localStorage.getItem('mapper.output'));
  const [progress, setProgress] = useState<number | null>(null);
  const [failure, setFailure] = useState('');
  const [uploaded, setUploaded] = useState<SourceFile | null>(null);
  const [restoredSplit, setRestoredSplit] = useState<FileSplit | null>(null);
  const [keepWorkbook, setKeepWorkbook] = useState(false);
  const [manualHeaders, setManualHeaders] = useState(false);
  const restore = useRef<AbortController | null>(null);
  const operation = useRef<AbortController | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const active = schemas?.filter(schema => schema.active);
  const output = selected === '' ? '' : preferredOutput(active ?? [], selected)?.output_schema_id ?? '';
  const split = uploaded?.split ?? restoredSplit;

  useEffect(() => () => operation.current?.abort(), []);
  useEffect(() => {
    const last = window.sessionStorage.getItem('mapper.lastPipelineSplit');
    if (!last) return;
    const controller = new AbortController();
    restore.current = controller;
    void getSplit(last, controller.signal).then(value => {
      if (!controller.signal.aborted) setRestoredSplit(value);
    }).catch(() => {});
    return () => controller.abort();
  }, []);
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
    restore.current?.abort();
    setRestoredSplit(null);
    window.sessionStorage.removeItem('mapper.lastPipelineSplit');
    if (!file.size || !/\.(xlsx|csv)$/i.test(file.name)) {
      setFailure(!file.size ? `${file.name} is empty. Choose a roster containing headers and data.` : `${file.name} has an unsupported file type. Choose an Excel (.xlsx) or UTF-8 CSV file.`);
      if (input.current) input.current.value = '';
      return;
    }
    const controller = new AbortController();
    operation.current = controller;
    setProgress(0);
    try {
      const result = await uploadRoster(
        file, setProgress, controller.signal, output || undefined, keepWorkbook ? 'keep' : 'auto', manualHeaders,
      );
      if (!controller.signal.aborted) {
        window.localStorage.setItem('mapper.output', output);
        if (result.split?.sheet_pipeline) window.sessionStorage.setItem('mapper.lastPipelineSplit', result.split.split_id);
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
        <p id="output-format-help">Choose the output format for this file. Mapping uses the standard columns and output fields for that format.</p>
        <select className="form-select" aria-label="Output format" aria-describedby="output-format-help" value={output} disabled={disabled} onChange={event => {
          setSelected(event.target.value);
          window.localStorage.setItem('mapper.output', event.target.value);
        }}>
          <option value="">Legacy catalogue</option>
          {active?.map(schema => <option key={schema.output_schema_id} value={schema.output_schema_id}>
            {outputLabel(schema)}
          </option>)}
        </select>
        {schemas === null && !loadError && <p className="mt-2 mb-0" role="status">Loading output formats…</p>}
        {loadError && <div className="alert alert-warning mt-3 mb-0" role="alert">{loadError} <button className="btn btn-outline-primary btn-sm" onClick={() => setAttempt(value => value + 1)}>Try again</button></div>}
      </section>
      <div className="process-step-arrow" aria-hidden="true">↓</div>
      <section className="note-card process-step" aria-labelledby="select-file-title">
        <h2 id="select-file-title">Select a File to Map</h2>
        <p id="select-file-help">Choose an Excel (.xlsx) or CSV roster. The file splitter runs automatically after upload.</p>
        <label className="form-check mb-3">
          <input className="form-check-input" type="checkbox" checked={keepWorkbook} disabled={disabled} onChange={event => setKeepWorkbook(event.target.checked)} />
          <span className="form-check-label">Keep standard workbooks together</span>
        </label>
        <label className="form-check mb-3">
          <input className="form-check-input" type="checkbox" checked={manualHeaders} disabled={disabled} onChange={event => setManualHeaders(event.target.checked)} />
          <span className="form-check-label">Review all headers before starting mapping</span>
        </label>
        <label className={`btn btn-primary upload-picker ${disabled ? 'disabled' : ''}`}>
          Choose file<input ref={input} className="visually-hidden" aria-label="Roster file" aria-describedby="select-file-help" type="file" accept=".xlsx,.csv" disabled={disabled} onChange={event => void upload(event.target.files?.[0])} />
        </label>
        {uploading && <div className="operation-status mt-3" role="status">
          {progress === 100 ? 'Upload complete. Waiting for processing results…' : <>Uploading file… <progress max={100} value={progress} aria-label="Upload progress" /></>}
        </div>}
        {uploaded && !uploaded.split && <div className="upload-result">
          <span role="status"><strong>{uploaded.original_filename}</strong> uploaded.</span>
          <div className="upload-result-actions">
            <a className="btn btn-primary" href={workspaceLink('headers', uploaded.source_file_id)}>Review uploaded headers</a>
            <a className="btn btn-outline-primary" href="#file-lifecycle">View File Lifecycle</a>
          </div>
        </div>}
      </section>
      <div className="process-step-arrow" aria-hidden="true">↓</div>
      <section className="note-card process-step" aria-labelledby="splitter-title" aria-busy={uploading}>
        <h2 id="splitter-title">Validate and Split</h2>
        {failure && <div className="alert alert-danger mb-0" role="alert">{failure}</div>}
        {split
          ? <FileSplitterResult split={split} />
          : !failure && <p className="mb-0">{progress === 100
            ? 'Waiting for the splitter to return the workbook count and sheet names…'
            : 'Split workbooks appear here after upload.'}</p>}
      </section>
      <div className="process-step-arrow" aria-hidden="true">↓</div>
      <section className="note-card process-step" aria-labelledby="complexity-title" aria-busy={uploading}>
        <h2 id="complexity-title">Complexity Processing</h2>
        {split?.outputs.some(item => item.complexity)
          ? <ComplexityResult split={split} />
          : <p className="mb-0">{failure ? 'Waiting for a valid upload.' : progress === 100
            ? 'Waiting for complexity results. Header review opens for ready files.'
            : 'Files ready for header review appear here.'}</p>}
      </section>
      {split?.sheet_pipeline && <>
        <div className="process-step-arrow" aria-hidden="true">↓</div>
        <SplitPipelineResults key={split.split_id} split={split} />
      </>}
    </div>
  </div>;
}
