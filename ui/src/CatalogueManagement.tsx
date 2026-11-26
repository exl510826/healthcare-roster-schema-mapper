import { useEffect, useId, useRef, useState } from 'react';
import OutputVersionManager from './OutputVersionManager';
import { listOutputSchemas, type OutputSchema } from './outputSchemaApi';
import type { FormEvent, ReactNode, Ref, RefObject } from 'react';
import { catalogueRequest, downloadCatalogue, saveCatalogue } from './catalogueApi';
import type { CanonicalInput, CanonicalSaveInput, LobInput, ManagedColumn, Version } from './catalogueApi';
import type { LobTarget } from './api';
import MetricFilters from './MetricFilters';

const types = ['string', 'integer', 'decimal', 'boolean', 'date', 'datetime'];
const blankCanonical = (): CanonicalInput => ({ canonical_id: '', canonical_name: '', description: '', business_definition: '', domain: '', data_type: 'string', field_type: 'scalar', vector_target_template: null, negative_keywords: [], example_values: [], valid_lob_target_ids: [], default_lob_target_id: null, alias_records: [], active: true });
const blankLob = (): LobInput => ({ lob_target_id: '', lob_target_name: '', lob: '', entity: '', state: '', active: true });
const message = (error: unknown) => error instanceof Error ? error.message : 'Operation failed. Please retry.';
const activeOptions = [{ value: 'all', label: 'All entries' }, { value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }];
const versionOptions = [{ value: 'all', label: 'All versions' }, { value: 'current', label: 'Current version' }, { value: 'previous', label: 'Previous versions' }];
const matchesActive = (item: { active: boolean }, filter: string) => filter === 'all' || item.active === (filter === 'true');

function TextField({ label, value, onChange, required = false, readOnly = false, maxLength = 80, multiline = false, inputRef }: {
  label: string; value: string; onChange: (value: string) => void; required?: boolean; readOnly?: boolean; maxLength?: number; multiline?: boolean; inputRef?: Ref<HTMLInputElement>;
}) {
  const props = { className: 'form-control', value, onChange: (event: { target: { value: string } }) => onChange(event.target.value), required, readOnly, maxLength };
  return <label className="catalogue-field">{label}{multiline ? <textarea {...props} rows={3} /> : <input {...props} ref={inputRef} />}</label>;
}

function LobFields({ value, onChange, isNew, nameRef }: {
  value: LobInput; onChange: (value: LobInput) => void; isNew: boolean; nameRef?: Ref<HTMLInputElement>;
}) {
  return <div className="catalogue-form-grid">
    <TextField label="LOB Target ID" value={value.lob_target_id} required readOnly={!isNew} onChange={text => onChange({ ...value, lob_target_id: text })} />
    <TextField label="LOB Target Name" value={value.lob_target_name} required maxLength={120} inputRef={nameRef} onChange={text => onChange({ ...value, lob_target_name: text })} />
    <TextField label="LOB" value={value.lob} required onChange={text => onChange({ ...value, lob: text })} />
    <TextField label="Entity" value={value.entity ?? ''} onChange={text => onChange({ ...value, entity: text })} />
    <TextField label="State" value={value.state ?? ''} onChange={text => onChange({ ...value, state: text })} />
  </div>;
}

function CatalogueDialog({ title, busy, onCancel, firstField, children }: {
  title: string; busy: boolean; onCancel: () => void; firstField: RefObject<HTMLInputElement | null>; children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const popup = dialog.current;
    const previous = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    popup?.showModal();
    firstField.current?.focus();
    document.body.style.overflow = 'hidden';
    return () => {
      popup?.close();
      document.body.style.overflow = previousOverflow;
      previous?.focus();
    };
  }, [firstField]);

  return <dialog ref={dialog} className="model-calls-dialog catalogue-dialog" aria-labelledby={titleId} onCancel={event => {
    event.preventDefault();
    if (!busy) onCancel();
  }}>
    <div className="model-calls-heading mb-3">
      <h2 id={titleId}>{title}</h2>
      <button type="button" className="btn btn-outline-secondary" onClick={onCancel} disabled={busy}>Close</button>
    </div>
    {children}
  </dialog>;
}

function CanonicalForm({ initial, isNew, lobs, onSave, onCancel, busy, error, outputLob }: {
  initial: CanonicalInput; isNew: boolean; lobs: LobTarget[]; onSave: (value: CanonicalSaveInput) => void; onCancel: () => void; busy: boolean; error: string; outputLob?: string;
}) {
  const firstField = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(initial);
  const [target, setTarget] = useState(blankLob);
  const [negative, setNegative] = useState(initial.negative_keywords.join('\n'));
  const [examples, setExamples] = useState(initial.example_values.join('\n'));
  const update = <K extends keyof CanonicalInput>(key: K, next: CanonicalInput[K]) => setValue(previous => ({ ...previous, [key]: next }));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSave({
      ...value,
      negative_keywords: negative.split('\n').filter(text => text.trim()),
      example_values: examples.split('\n').filter(text => text.trim()),
      ...(isNew ? { lob_target: target } : {}),
    });
  };
  const defaultTargets = lobs.filter(lob =>
    (lob.active || lob.lob_target_id === value.default_lob_target_id) &&
    (!value.valid_lob_target_ids.length || value.valid_lob_target_ids.includes(lob.lob_target_id)),
  );

  return <CatalogueDialog title={isNew ? 'Add Standard Column' : 'Edit Standard Column'} busy={busy} onCancel={onCancel} firstField={firstField}>
    <form aria-label="Canonical editor" onSubmit={submit}>
    <fieldset disabled={busy}><div className="catalogue-form-grid">
      <TextField label="Canonical ID" value={value.canonical_id} required readOnly={!isNew} inputRef={isNew ? firstField : undefined} onChange={text => update('canonical_id', text)} />
      <TextField label="Canonical Name" value={value.canonical_name} required maxLength={120} inputRef={isNew ? undefined : firstField} onChange={text => update('canonical_name', text)} />
      <TextField label="Domain" value={value.domain} required onChange={text => update('domain', text)} />
      <label className="catalogue-field">Data Type<select className="form-select" value={value.data_type} onChange={event => update('data_type', event.target.value)}>{types.map(type => <option key={type}>{type}</option>)}</select></label>
      <label className="catalogue-field">Field kind<select className="form-select" value={value.field_type || 'scalar'} onChange={event => setValue(previous => ({ ...previous, field_type: event.target.value as 'scalar' | 'vector', vector_target_template: event.target.value === 'vector' ? previous.vector_target_template || '' : null }))}><option value="scalar">Scalar — one occurrence</option><option value="vector">Vector — repeating occurrences</option></select></label>
      {value.field_type === 'vector' && <TextField label="Vector target template" value={value.vector_target_template || ''} required maxLength={100} onChange={text => update('vector_target_template', text)} />}
      <TextField label="Description" value={value.description} multiline maxLength={1000} onChange={text => update('description', text)} />
      <TextField label="Business Definition" value={value.business_definition} multiline maxLength={4000} onChange={text => update('business_definition', text)} />
      <TextField label="Negative keywords (one per line)" value={negative} multiline maxLength={100000} onChange={setNegative} />
      <TextField label="Synthetic example values (one per line)" value={examples} multiline maxLength={100000} onChange={setExamples} />
    </div>
    {isNew && <fieldset className="mt-4">
      <legend className="fs-5">New LOB target</legend>
      <p>Enter the output field to create for this standard column.{outputLob && <> Use <strong>{outputLob}</strong> for LOB.</>}</p>
      {value.field_type === 'vector' && <p>Use the same repeating name as the template, for example <code>Specialty_*</code>.</p>}
      <LobFields value={target} isNew onChange={setTarget} />
    </fieldset>}
    <fieldset className="mt-3"><legend className="fs-5">Aliases and abbreviations</legend>
      {value.alias_records.map((alias, index) => <div className="catalogue-alias-row" key={index}>
        <TextField label={`Alias text ${index + 1}`} value={alias.alias_text} maxLength={200} required onChange={text => update('alias_records', value.alias_records.map((item, i) => i === index ? { ...item, alias_text: text } : item))} />
        <label>Alias type {index + 1}<select className="form-select" value={alias.alias_type} onChange={event => update('alias_records', value.alias_records.map((item, i) => i === index ? { ...item, alias_type: event.target.value as 'alias' | 'abbreviation' } : item))}><option value="alias">Alias</option><option value="abbreviation">Abbreviation</option></select></label>
        <label className="form-check"><input className="form-check-input" type="checkbox" checked={alias.active} onChange={event => update('alias_records', value.alias_records.map((item, i) => i === index ? { ...item, active: event.target.checked } : item))} />Alias active {index + 1}</label>
        {!alias.alias_text && <button type="button" className="btn btn-outline-secondary" onClick={() => update('alias_records', value.alias_records.filter((_, i) => i !== index))}>Remove empty alias</button>}
      </div>)}
      <button className="btn btn-outline-primary btn-sm mt-2" type="button" onClick={() => update('alias_records', [...value.alias_records, { alias_text: '', alias_type: 'alias', active: true }])}>Add alias or abbreviation</button>
      <p className="small text-secondary mt-2">Uncheck Active to retain an alias as inactive. Normalization changes punctuation and spacing only.</p>
    </fieldset>
    {!isNew && <><fieldset className="mt-3"><legend className="fs-5">Allowed LOB Targets</legend><p>Choose which output fields reviewers can use.</p>
      {lobs.filter(lob => lob.active || value.valid_lob_target_ids.includes(lob.lob_target_id)).map(lob => <label className="form-check" key={lob.lob_target_id}><input className="form-check-input" type="checkbox" checked={value.valid_lob_target_ids.includes(lob.lob_target_id)} onChange={event => { const allowed = event.target.checked ? [...value.valid_lob_target_ids, lob.lob_target_id] : value.valid_lob_target_ids.filter(id => id !== lob.lob_target_id); setValue(previous => ({ ...previous, valid_lob_target_ids: allowed, default_lob_target_id: allowed.length === 1 ? allowed[0] : !allowed.length || allowed.includes(previous.default_lob_target_id ?? '') ? previous.default_lob_target_id : null })); }} />{lob.lob_target_name} <small>({lob.lob_target_id}{lob.active ? '' : ' · inactive'})</small></label>)}
    </fieldset>
    <label className="catalogue-field mt-3">Default LOB Target
      <select className="form-select" required={Boolean(outputLob)} value={value.default_lob_target_id ?? ''} onChange={event => update('default_lob_target_id', event.target.value || null)}>
        <option value="">{outputLob ? 'Choose an output field' : 'Not configured'}</option>
        {defaultTargets.map(lob => <option value={lob.lob_target_id} key={lob.lob_target_id}>{lob.lob_target_name}{lob.active ? '' : ' · inactive'}</option>)}
      </select>
      <small>The app selects this output field when it maps a column.</small>
    </label></>}
    <label className="form-check mt-3"><input className="form-check-input" type="checkbox" checked={value.active} onChange={event => update('active', event.target.checked)} />Standard column is active</label>
    <div className="catalogue-dialog-actions mt-4">
      {error && <div className="alert alert-danger catalogue-errors mb-3" role="alert">{error}</div>}
      <div className="d-flex gap-2 flex-wrap">
        <button className="btn btn-primary" type="submit">{busy ? 'Saving…' : 'Save Standard Column'}</button>
        <button className="btn btn-outline-secondary" type="button" onClick={onCancel}>Cancel</button>
      </div>
    </div></fieldset>
    </form>
  </CatalogueDialog>;
}

function LobForm({ initial, isNew, onSave, onCancel, busy, error }: {
  initial: LobInput; isNew: boolean; onSave: (value: LobInput) => void; onCancel: () => void; busy: boolean; error: string;
}) {
  const [value, setValue] = useState(initial);
  const nameField = useRef<HTMLInputElement>(null);
  const form = <form className={isNew ? 'note-card mt-4' : undefined} aria-label="LOB target editor" onSubmit={event => { event.preventDefault(); onSave(value); }}>
    {isNew && <h2>Add LOB Target</h2>}
    <fieldset disabled={busy}>
      <LobFields value={value} isNew={isNew} onChange={setValue} nameRef={nameField} />
      <label className="form-check mt-3">
        <input type="checkbox" className="form-check-input" checked={value.active} onChange={event => setValue(previous => ({ ...previous, active: event.target.checked }))} />
        LOB active
      </label>
      <div className="catalogue-dialog-actions mt-4">
        {error && <div className="alert alert-danger catalogue-errors mb-3" role="alert">{error}</div>}
        <div className="d-flex gap-2 flex-wrap">
          <button type="submit" className="btn btn-primary">{busy ? 'Saving…' : 'Save LOB target'}</button>
          <button type="button" className="btn btn-outline-secondary" onClick={onCancel}>Cancel</button>
        </div>
      </div>
    </fieldset>
  </form>;
  return isNew ? form : <CatalogueDialog title="Edit LOB Target" busy={busy} onCancel={onCancel} firstField={nameField}>{form}</CatalogueDialog>;
}

export default function CatalogueManagement() {
  const [tab, setTab] = useState<'canonical' | 'lob' | 'versions'>('canonical');
  const [columns, setColumns] = useState<ManagedColumn[]>([]);
  const [lobs, setLobs] = useState<LobTarget[]>([]);
  const [version, setVersion] = useState<Version | null>(null);
  const [schemas, setSchemas] = useState<OutputSchema[]>([]);
  const [history, setHistory] = useState<Version[]>([]);
  const [versionDetail, setVersionDetail] = useState<Version | null>(null);
  const [versionFilter, setVersionFilter] = useState('all');
  const [q, setQ] = useState(''); const [active, setActive] = useState('all');
  const [domain, setDomain] = useState(''); const [type, setType] = useState(''); const [lob, setLob] = useState('');
  const [sort, setSort] = useState('canonical_name'); const [descending, setDescending] = useState(false);
  const [canonical, setCanonical] = useState<CanonicalInput | null>(null);
  const [lobEdit, setLobEdit] = useState<LobInput | null>(null);
  const [isNew, setIsNew] = useState(false); const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false); const [loading, setLoading] = useState(true);
  const [error, setError] = useState(''); const [notice, setNotice] = useState('');
  const [editorError, setEditorError] = useState('');
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importError, setImportError] = useState('');
  const [importNotice, setImportNotice] = useState('');
  const activeSchema = schemas.find(schema => schema.active);
  const scope = activeSchema ? `&output_schema_id=${encodeURIComponent(activeSchema.output_schema_id)}` : '';

  useEffect(() => {
    const controller = new AbortController(); setLoading(true); setError('');
    const query = new URLSearchParams({ q, active: 'all', domain, data_type: type, lob });
    const timer = window.setTimeout(async () => {
      try {
        const options = { signal: controller.signal };
        const nextSchemas = await listOutputSchemas(true, controller.signal);
        const output = nextSchemas.find(schema => schema.active);
        const scopeQuery = output ? `&output_schema_id=${encodeURIComponent(output.output_schema_id)}` : '';
        const [nextColumns, nextLobs, nextVersion, nextHistory] = await Promise.all([
          catalogueRequest<ManagedColumn[]>(`canonical-columns?${query}${scopeQuery}`, options),
          catalogueRequest<LobTarget[]>(`lob-targets?active=all${scopeQuery}`, options),
          catalogueRequest<Version>('catalogue/version', options),
          catalogueRequest<Version[]>('catalogue/versions', options),
        ]);
        if (!controller.signal.aborted) {
          setSchemas(nextSchemas); setColumns(nextColumns); setLobs(nextLobs); setVersion(nextVersion); setHistory(nextHistory);
        }
      } catch (error) { if (!controller.signal.aborted) setError(message(error)); }
      finally { if (!controller.signal.aborted) setLoading(false); }
    }, 180);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [q, domain, type, lob, revision]);

  async function perform(
    action: () => Promise<unknown>, success: string, refresh = true,
    onError = setError, onSuccess = setNotice,
  ) {
    setBusy(true); setError(''); setNotice(''); onError('');
    try {
      await action(); onSuccess(success);
      if (refresh) { setLoading(true); setRevision(value => value + 1); }
      return true;
    }
    catch (error) { onError(message(error)); return false; }
    finally { setBusy(false); }
  }
  async function save(value: CanonicalSaveInput | LobInput, kind: 'canonical' | 'lob') {
    const path = kind === 'canonical' ? 'canonical-columns' : 'lob-targets';
    const id = 'canonical_id' in value ? value.canonical_id : value.lob_target_id;
    const endpoint = isNew ? path : `${path}/${encodeURIComponent(id)}`;
    const saved = await perform(
      () => saveCatalogue(`${endpoint}${scope ? `?${scope.slice(1)}` : ''}`, value, isNew),
      kind === 'canonical' ? 'Standard column saved.' : 'Configuration saved.',
      true, setEditorError,
    );
    if (saved) { setCanonical(null); setLobEdit(null); }
  }
  async function importCatalogue(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!importFile) return;
    const form = event.currentTarget;
    const data = new FormData();
    data.append('file', importFile);
    const format = importFile.name.toLowerCase().endsWith('.csv') ? 'csv' : 'json';
    setImportNotice('');
    const saved = await perform(
      () => catalogueRequest(`catalogue/import?format=${format}${scope}`, { method: 'POST', body: data }),
      'Catalogue import saved.', true, setImportError, setImportNotice,
    );
    if (saved) { form.reset(); setImportFile(null); }
  }
  const matchingLobs = lobs.filter(item => !item.vector_canonical_id && `${item.lob_target_id} ${item.lob_target_name} ${item.lob} ${item.entity} ${item.state}`.toLowerCase().includes(q.toLowerCase()));
  const listedLobs = matchingLobs.filter(item => matchesActive(item, active));
  const sorted = columns.filter(item => matchesActive(item, active)).sort((a, b) => String(a[sort as keyof ManagedColumn]).localeCompare(String(b[sort as keyof ManagedColumn])) * (descending ? -1 : 1));
  const matchesVersion = (item: Version, filter: string) => filter === 'all' || (item.catalogue_version_id === version?.catalogue_version_id) === (filter === 'current');
  const changeVersionFilter = (value: string) => { setVersionFilter(value); setVersionDetail(null); };
  function editColumn(column: ManagedColumn) {
    setEditorError('');
    setIsNew(false); setCanonical({ ...blankCanonical(), ...Object.fromEntries(Object.keys(blankCanonical()).map(key => [key, column[key as keyof ManagedColumn] ?? blankCanonical()[key as keyof CanonicalInput]])) , alias_records: (column.alias_records ?? []).map(alias => ({ alias_text: alias.alias_text, alias_type: alias.alias_type, active: alias.active })) } as CanonicalInput);
  }
  function editLob({ lob_target_id, lob_target_name, lob, entity, state, active }: LobTarget) {
    setEditorError('');
    setIsNew(false);
    setLobEdit({ lob_target_id, lob_target_name, lob, entity, state, active });
  }
  function downloadButton(kind: 'canonical' | 'lob') {
    return <button type="button" className="btn btn-outline-primary" disabled={busy || loading} onClick={() => void perform(
      () => downloadCatalogue('csv', kind, activeSchema?.output_schema_id),
      'CSV downloaded, including inactive entries.', false,
    )}>Download CSV</button>;
  }
  return <>
    <h1>Standard Columns</h1><p className="page-intro">Manage the fields rosters map to, including their definitions, aliases, and output targets.</p>
    {error && <div className="alert alert-danger catalogue-errors" role="alert">{error}<div><button className="btn btn-sm btn-outline-danger mt-2" onClick={() => setRevision(value => value + 1)}>Try again</button></div></div>}
    {notice && <p className="alert alert-info" role="status">{notice}</p>}
    <div className="d-flex gap-2 flex-wrap mb-4" role="group" aria-label="Catalogue views">{(['canonical', 'lob', 'versions'] as const).map(item => <button key={item} className={`btn ${tab === item ? 'btn-primary' : 'btn-outline-primary'}`} aria-pressed={tab === item} disabled={busy} onClick={() => { setTab(item); setCanonical(null); setLobEdit(null); setQ(''); }}>{item === 'canonical' ? 'Canonical definitions' : item === 'lob' ? 'LOB targets' : 'Version history'}</button>)}</div>
    {tab !== 'versions' && <>
      <MetricFilters<{ active: boolean }> label={tab === 'canonical' ? 'Standard column filters' : 'LOB target filters'} items={tab === 'canonical' ? columns : matchingLobs} options={activeOptions} value={active} onChange={setActive} matches={matchesActive} />
      <div className="catalogue-filters mb-3"><label>Search catalogue<input className="form-control" type="search" value={q} onChange={event => setQ(event.target.value)} placeholder="ID, name, alias, description or domain" /></label><label>Active filter<select className="form-select" value={active} onChange={event => setActive(event.target.value)}><option value="all">Active and inactive</option><option value="true">Active only</option><option value="false">Inactive only</option></select></label>
        {tab === 'canonical' && <><label>Domain filter<input className="form-control" value={domain} onChange={event => setDomain(event.target.value)} /></label><label>Data type filter<select className="form-select" value={type} onChange={event => setType(event.target.value)}><option value="">All types</option>{types.map(item => <option key={item}>{item}</option>)}</select></label><label>LOB applicability filter<select className="form-select" value={lob} onChange={event => setLob(event.target.value)}><option value="">All applicability</option>{lobs.map(item => <option key={item.lob_target_id} value={item.lob_target_id}>{item.lob_target_name}</option>)}</select></label><label>Sort catalogue<select className="form-select" value={sort} onChange={event => setSort(event.target.value)}>{['canonical_id', 'canonical_name', 'domain', 'data_type', 'active'].map(item => <option key={item}>{item}</option>)}</select></label><button className="btn btn-outline-primary" onClick={() => setDescending(value => !value)}>{descending ? 'Descending' : 'Ascending'}</button></>}
      </div>
      <div className="d-flex gap-2 flex-wrap mb-3" role="group" aria-label={tab === 'canonical' ? 'Standard column actions' : 'LOB target actions'}>
        <button className="btn btn-primary" disabled={busy || loading} onClick={() => {
          setIsNew(true); setEditorError('');
          if (tab === 'canonical') setCanonical(blankCanonical());
          else setLobEdit({ ...blankLob(), lob: activeSchema?.source_lob ?? '' });
        }}>{tab === 'canonical' ? 'Add Standard Column' : 'Add LOB Target'}</button>
        {downloadButton(tab)}
      </div>
      {loading && <p role="status">Loading canonical columns…</p>}
      {!loading && tab === 'canonical' && <section className="catalogue-panel" aria-label="Canonical catalogue"><div className="panel-heading"><h2>Column definitions</h2><span>{columns.filter(item => item.active).length} active columns</span></div><div className="table-responsive"><table className="table catalogue-management-table align-middle mb-0"><thead><tr>{['Canonical ID / Name', 'Domain', 'Data type', 'Aliases / abbreviations', 'Active', 'Actions'].map(label => <th key={label}>{label}</th>)}</tr></thead><tbody>{sorted.map(item => <tr key={item.canonical_id}><td><code>{item.canonical_id}</code><strong className="d-block">{item.canonical_name}</strong><small className="d-block">{item.field_type === 'vector' ? `Vector · ${item.vector_target_template}` : 'Scalar'}</small><span className="column-description">{item.description}</span></td><td>{item.domain}</td><td>{item.data_type}</td><td>{[...(item.aliases ?? []), ...(item.abbreviations ?? [])].join(', ') || '—'}</td><td>{item.active ? 'Active' : 'Inactive'}</td><td><div className="d-flex gap-2 flex-wrap"><button className="btn btn-sm btn-outline-primary" disabled={busy} aria-label={`Edit ${item.canonical_id}`} onClick={() => editColumn(item)}>Edit</button><button className="btn btn-sm btn-outline-secondary" disabled={busy} onClick={() => void perform(() => catalogueRequest(`canonical-columns/${encodeURIComponent(item.canonical_id)}/${item.active ? 'deactivate' : 'activate'}`, { method: 'POST' }), 'Canonical activation updated.')} aria-label={`${item.active ? 'Deactivate' : 'Reactivate'} ${item.canonical_id}`}>{item.active ? 'Deactivate' : 'Reactivate'}</button></div></td></tr>)}</tbody></table></div>{!sorted.length && <p className="p-4">{q || domain || type || lob || active !== 'all' ? 'No standard columns match these filters.' : 'No canonical columns yet.'}</p>}</section>}
      {tab === 'lob' && !loading && <section className="catalogue-panel"><div className="table-responsive"><table className="table catalogue-management-table align-middle mb-0"><thead><tr>{['LOB Target ID', 'Name', 'LOB', 'Entity', 'State', 'Active', 'Actions'].map(label => <th key={label}>{label}</th>)}</tr></thead><tbody>{listedLobs.map(item => <tr key={item.lob_target_id}><td><code>{item.lob_target_id}</code></td><td>{item.lob_target_name}</td><td>{item.lob}</td><td>{item.entity || 'Unspecified'}</td><td>{item.state || 'Unspecified'}</td><td>{item.active ? 'Active' : 'Inactive'}</td><td><button className="btn btn-outline-primary btn-sm" disabled={busy} onClick={() => editLob(item)}>Edit {item.lob_target_id}</button> <button className="btn btn-outline-secondary btn-sm" disabled={busy} onClick={() => void perform(() => catalogueRequest(`lob-targets/${encodeURIComponent(item.lob_target_id)}/${item.active ? 'deactivate' : 'activate'}`, { method: 'POST' }), 'LOB target activation updated.')} aria-label={`${item.active ? 'Deactivate' : 'Reactivate'} ${item.lob_target_id}`}>{item.active ? 'Deactivate' : 'Reactivate'}</button></td></tr>)}</tbody></table></div>{!listedLobs.length && <p className="p-4">No LOB targets match.</p>}</section>}
      {canonical && tab === 'canonical' && <CanonicalForm key={`${isNew}-${canonical.canonical_id}`} initial={canonical} isNew={isNew} lobs={lobs} busy={busy} error={editorError} outputLob={activeSchema?.source_lob} onCancel={() => setCanonical(null)} onSave={value => void save(value, 'canonical')} />}
      {lobEdit && tab === 'lob' && <LobForm key={`${isNew}-${lobEdit.lob_target_id}`} initial={lobEdit} isNew={isNew} busy={busy} error={editorError} onCancel={() => setLobEdit(null)} onSave={value => void save(value, 'lob')} />}
    </>}
    {tab === 'versions' && <>
      <MetricFilters label="Catalogue version filters" items={history} options={versionOptions} value={versionFilter} onChange={changeVersionFilter} matches={matchesVersion} />
      <div className="catalogue-filters mb-3"><label>Version filter<select className="form-select" value={versionFilter} onChange={event => changeVersionFilter(event.target.value)}>{versionOptions.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label></div>
      <section className="catalogue-panel"><div className="table-responsive"><table className="table catalogue-management-table"><thead><tr><th>Version</th><th>Created At</th><th>Change Summary</th><th>Snapshot Hash</th></tr></thead><tbody>{history.filter(item => matchesVersion(item, versionFilter)).map(item => <tr key={item.catalogue_version_id}><td><button className="btn btn-link" onClick={() => void perform(async () => setVersionDetail(await catalogueRequest<Version>(`catalogue/versions/${item.catalogue_version_id}`)), 'Version snapshot loaded.')}>Version {item.version_number}</button></td><td>{new Date(item.created_at + (item.created_at.endsWith('Z') ? '' : 'Z')).toLocaleString()}</td><td>{item.change_summary}</td><td><code className="catalogue-hash">{item.snapshot_hash}</code></td></tr>)}</tbody></table></div>
        {!history.some(item => matchesVersion(item, versionFilter)) && <p className="p-4 mb-0">No matching catalogue versions.</p>}
        {versionDetail && <div className="p-3"><h2>Version {versionDetail.version_number} snapshot</h2><pre className="catalogue-snapshot">{JSON.stringify(JSON.parse(versionDetail.snapshot_json ?? '{}'), null, 2)}</pre></div>}
      </section>
    </>}
    <section className="note-card mt-4 mb-4" aria-label="Catalogue import">
      <h2>Import catalogue</h2>
      <p>Use the sample to link a standard column to its output field.</p>
      <a className="btn btn-outline-primary mb-3" href={`${import.meta.env.BASE_URL}catalogue-sample.json`} download>Download sample</a>
      <form className="catalogue-filters" onSubmit={importCatalogue}>
        <label>Catalogue file<input className="form-control" type="file" required accept=".csv,.json" disabled={busy} onChange={event => {
          setImportFile(event.target.files?.[0] ?? null);
          setImportError('');
          setImportNotice('');
        }} /></label>
        <button className="btn btn-primary" disabled={busy || loading || !importFile}>Import catalogue</button>
      </form>
      {importError && <div className="alert alert-danger catalogue-errors mt-3 mb-0" role="alert">{importError}</div>}
      {importNotice && <p className="alert alert-info mt-3 mb-0" role="status">{importNotice}</p>}
    </section>
    <OutputVersionManager schemas={schemas} busy={busy || loading} perform={perform} onActivated={() => {
      setCanonical(null); setLobEdit(null); setQ(''); setDomain(''); setType(''); setLob(''); setActive('all');
      setImportError(''); setImportNotice('');
    }} />
  </>;
}
