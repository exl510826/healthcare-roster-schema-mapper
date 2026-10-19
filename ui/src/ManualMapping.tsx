import { useEffect, useMemo, useState } from 'react';
import LookupSelect from './LookupSelect';
import MemorySuggestions from './MemorySuggestions';
import SemanticCandidates from './SemanticCandidates';
import { downloadMappings, getMapping, saveMappings } from './mappingApi';
import type { MappingData } from './mappingApi';
import { acceptRecommendation, applyMemorySuggestion, approvalProblem, changedDecisions, createMappingRows, editMappingRow, NO_MAPPING, reviewMappingRow, rowChanged, selectSemanticCandidate, withLobDefault } from './mappingState';
import type { MappingRow } from './mappingState';
import { memoryTierLabel, resolveMemory } from './memoryApi';
import type { MemoryResult } from './memoryApi';
import { retrieveSemantic } from './semanticApi';
import type { SemanticResult } from './semanticApi';
import { getLobDefault, reasonHeader } from './reasoningApi';
import type { Recommendation } from './reasoningApi';
import { evaluatePolicy, policyLabel } from './policyApi';
import type { Governance } from './policyApi';
import PolicyDetails from './PolicyDetails';

const statusLabel = (status: string) => ({ unmapped: 'Unmapped', draft: 'Draft', approved: 'Approved', rejected: 'Rejected', no_mapping: 'No Mapping' }[status] ?? status);
const errorText = (error: unknown) => error instanceof Error ? error.message : 'Mapping operation failed. Try again.';
const rawName = (row: MappingRow) => row.raw_header.trim() ? row.raw_header : `[Blank column ${row.column_letter}]`;
const idleDirty = (_dirty: boolean) => {};

export default function ManualMapping({ fileId, sheetId, onDirtyChange = idleDirty }: { fileId: string; sheetId: string; onDirtyChange?: (dirty: boolean) => void }) {
  const [data, setData] = useState<MappingData | null>(null);
  const [rows, setRows] = useState<MappingRow[]>([]);
  const [busy, setBusy] = useState('Loading mappings…');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [conflict, setConflict] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [detailId, setDetailId] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [mapped, setMapped] = useState('all');
  const [status, setStatus] = useState('all');
  const [canonical, setCanonical] = useState('all');
  const [lob, setLob] = useState('all');
  const [sort, setSort] = useState('position');
  const [descending, setDescending] = useState(false);
  const [memory, setMemory] = useState<MemoryResult | null>(null);
  const [memoryBusy, setMemoryBusy] = useState(false);
  const [memoryError, setMemoryError] = useState('');
  const [semantic, setSemantic] = useState<SemanticResult | null>(null);
  const [semanticBusy, setSemanticBusy] = useState(false);
  const [semanticError, setSemanticError] = useState('');
  const [recommendations, setRecommendations] = useState<Record<string, Recommendation>>({});
  const [reasoningBusy, setReasoningBusy] = useState('');
  const [reasoningErrors, setReasoningErrors] = useState<Record<string, string>>({});
  const [governance, setGovernance] = useState<Record<string, Governance>>({});
  const [evaluatedKey, setEvaluatedKey] = useState('');
  const [policyError, setPolicyError] = useState('');
  const [policyAttempt, setPolicyAttempt] = useState(0);
  const [bulkApproval, setBulkApproval] = useState(false);
  const originals = useMemo(() => data ? createMappingRows(data) : [], [data]);
  const changes = changedDecisions(rows, originals);
  const dirty = changes.length > 0;
  const policyKey = JSON.stringify(changedDecisions(rows.filter(row => row.standardized_col_id && row.lob_target_id || row.status === 'no_mapping' || row.memory_negative), originals.map(row => ({ ...row, status: 'unmapped' }))));
  const currentGovernance = (id: string) => evaluatedKey === policyKey ? governance[id] : undefined;
  const canApprove = (row: MappingRow) => !approvalProblem(row) && !!currentGovernance(row.source_header_id) && currentGovernance(row.source_header_id)?.policy_outcome !== 'blocked';
  useEffect(() => {
    const controller = new AbortController();
    setPolicyError('');
    if (policyKey === '[]') return () => controller.abort();
    const timer = window.setTimeout(() => {
      void evaluatePolicy(fileId, sheetId, JSON.parse(policyKey), controller.signal).then(result => {
        if (!controller.signal.aborted) { setGovernance(Object.fromEntries(result.map(item => [item.source_header_id, item]))); setEvaluatedKey(policyKey); }
      }).catch(error => { if (!controller.signal.aborted) { setPolicyError(errorText(error)); setEvaluatedKey(''); } });
    }, 300);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [fileId, sheetId, policyKey, policyAttempt]);

  useEffect(() => {
    const controller = new AbortController(); setBusy('Loading mappings…'); setError('');
    getMapping(fileId, sheetId, controller.signal).then(result => {
      if (!controller.signal.aborted) { setData(result); setRows(createMappingRows(result)); setSelected([]); setConflict(false); }
    }).catch(error => { if (!controller.signal.aborted) setError(errorText(error)); }).finally(() => { if (!controller.signal.aborted) setBusy(''); });
    return () => controller.abort();
  }, [fileId, sheetId, loadAttempt]);
  useEffect(() => { onDirtyChange(dirty); }, [dirty, onDirtyChange]);
  useEffect(() => () => onDirtyChange(false), [onDirtyChange]);

  const canonicalName = (id: string | null, headerId?: string) => data?.canonical_columns.find(item => item.canonical_id === id)?.canonical_name ?? data?.decisions.find(item => item.standardized_col_id === id && (!headerId || item.source_header_id === headerId))?.standardized_col_name ?? id ?? '';
  const lobName = (id: string | null, headerId?: string) => data?.lob_targets.find(item => item.lob_target_id === id)?.lob_target_name ?? data?.decisions.find(item => item.lob_target_id === id && (!headerId || item.source_header_id === headerId))?.lob_target_name ?? id ?? '';
  const visible = rows.filter(row => row.raw_header.toLowerCase().includes(search.toLowerCase())
    && (mapped === 'all' || (mapped === 'unmapped' ? row.status === 'unmapped' : row.status !== 'unmapped'))
    && (status === 'all' || row.status === status || currentGovernance(row.source_header_id)?.policy_outcome === status)
    && (canonical === 'all' || (canonical === NO_MAPPING ? row.status === 'no_mapping' : row.standardized_col_id === canonical))
    && (lob === 'all' || row.lob_target_id === lob)).sort((a, b) => {
      const text = (row: MappingRow) => sort === 'raw' ? row.raw_header : sort === 'canonical' ? canonicalName(row.standardized_col_id) : sort === 'lob' ? lobName(row.lob_target_id) : row.status;
      const comparison = sort === 'position' ? a.column_index - b.column_index : text(a).localeCompare(text(b));
      return (descending ? -comparison : comparison) || a.column_index - b.column_index;
    });

  function refreshLob(id: string, canonicalId: string) {
    if (!canonicalId || canonicalId === NO_MAPPING) return;
    void getLobDefault(canonicalId).then(info => setRows(previous => previous.map(row => row.source_header_id === id && row.standardized_col_id === canonicalId && !row.lob_target_override ? withLobDefault(row, info.default_lob_target_id, info.lob_default_warning) : row))).catch(error => setRows(previous => previous.map(row => row.source_header_id === id && row.standardized_col_id === canonicalId ? { ...row, lob_default_warning: errorText(error) } : row)));
  }
  function edit(id: string, field: 'standardized_col_id' | 'lob_target_id', value: string) {
    const column = data?.canonical_columns.find(item => item.canonical_id === value);
    setRows(previous => previous.map(row => row.source_header_id === id ? field === 'standardized_col_id' && value !== NO_MAPPING ? withLobDefault(editMappingRow(row, field, value), column?.default_lob_target_id ?? null, column?.lob_default_warning) : editMappingRow(row, field, value) : row));
    if (field === 'standardized_col_id') refreshLob(id, value);
    setNotice(''); setError('');
  }
  function selectCandidate(id: string, canonicalId: string) {
    const column = data?.canonical_columns.find(item => item.canonical_id === canonicalId);
    setRows(previous => previous.map(row => row.source_header_id === id ? withLobDefault(selectSemanticCandidate(row, canonicalId), column?.default_lob_target_id ?? null, column?.lob_default_warning) : row));
    refreshLob(id, canonicalId);
  }
  function review(id: string, next: 'approved' | 'rejected') {
    setRows(previous => previous.map(row => row.source_header_id === id && (next === 'rejected' ? !approvalProblem(row) : canApprove(row)) ? reviewMappingRow(row, next) : row));
    setNotice('Review action staged. Click Save mappings to persist it.');
  }
  function bulkApprove() {
    const selectedRows = rows.filter(row => selected.includes(row.source_header_id));
    const ineligible = selectedRows.filter(row => approvalProblem(row) || currentGovernance(row.source_header_id)?.policy_outcome !== 'eligible');
    setBulkApproval(true);
    setRows(previous => previous.map(row => selected.includes(row.source_header_id) && !approvalProblem(row) && currentGovernance(row.source_header_id)?.policy_outcome === 'eligible' ? reviewMappingRow(row, 'approved') : row));
    setNotice(`${selectedRows.length - ineligible.length} row(s) staged for approval. ${ineligible.length ? `Ineligible columns: ${ineligible.map(row => row.column_letter).join(', ')}. Choose complete mappings; No Mapping rows need no approval.` : ''} Click Save mappings to persist.`);
  }
  async function save() {
    const incomplete = rows.filter(row => changes.some(change => change.source_header_id === row.source_header_id) && row.status !== 'no_mapping' && approvalProblem(row));
    if (incomplete.length) { setError(`Complete standardized column and LOB target for columns ${incomplete.map(row => row.column_letter).join(', ')} before saving.`); return; }
    setBusy('Saving mappings…'); setError(''); setNotice('');
    try {
      const governed = changes.map(item => ({ ...item, ...(currentGovernance(item.source_header_id) ? { policy_version_id: currentGovernance(item.source_header_id)!.policy_version_id } : {}) }));
      let result: MappingData;
      if (bulkApproval) result = await saveMappings(fileId, sheetId, governed, undefined, 'bulk');
      else if (!governed.some(item => ['approved', 'no_mapping'].includes(item.status))) result = await saveMappings(fileId, sheetId, governed);
      else {
        result = data!;
        const drafts = governed.filter(item => !['approved', 'no_mapping'].includes(item.status));
        if (drafts.length) result = await saveMappings(fileId, sheetId, drafts);
        for (const item of governed.filter(item => ['approved', 'no_mapping'].includes(item.status))) result = await saveMappings(fileId, sheetId, [item]);
      }
      setData(result); setRows(createMappingRows(result)); setBulkApproval(false); setSelected([]); setNotice('Saved mappings. Edited reviewed mappings are returned to Draft.');
    }
    catch (error) { const text = errorText(error); setError(text); if ((error as { status?: number }).status === 409 && !text.startsWith('Semantic evidence') && !text.startsWith('AI evidence')) setConflict(true); }
    finally { setBusy(''); }
  }
  async function exportSaved(format: 'csv' | 'json') {
    setBusy('Exporting saved mappings…'); setError('');
    try { await downloadMappings(fileId, sheetId, format); setNotice('Exported saved decisions only. Unsaved edits were not included.'); }
    catch (error) { setError(errorText(error)); } finally { setBusy(''); }
  }
  async function retrieve() {
    setSemanticBusy(true); setSemanticError('');
    try { setSemantic(await retrieveSemantic(fileId, sheetId)); } catch (error) { setSemanticError(errorText(error)); } finally { setSemanticBusy(false); }
  }
  async function resolve() {
    setMemoryBusy(true); setMemoryError('');
    try { setMemory(await resolveMemory(fileId, sheetId)); } catch (error) { setMemoryError(errorText(error)); } finally { setMemoryBusy(false); }
  }
  async function reason(id: string) {
    setReasoningBusy(id); setReasoningErrors(previous => ({ ...previous, [id]: '' }));
    try { const result = await reasonHeader(fileId, sheetId, id); setRecommendations(previous => ({ ...previous, [id]: result })); setSemantic(previous => ({ rows: [...(previous?.rows.filter(item => item.source_header_id !== id) ?? []), result] })); if (result.recommendation_token) setRows(previous => previous.map(row => row.source_header_id === id ? { ...row, recommendation_token: result.recommendation_token } : row)); }
    catch (error) { setReasoningErrors(previous => ({ ...previous, [id]: errorText(error) })); } finally { setReasoningBusy(''); }
  }
  const detail = rows.find(row => row.source_header_id === detailId);

  return <section className="manual-mapping" aria-label="Manual mapping workspace">
    <div className="mapping-heading"><div><div className="eyebrow">HUMAN REVIEW · PHASE 10</div><h2>Map your source columns</h2><p>Choose a standardized column, review its LOB target, then save.</p></div><span className={`mapping-save-state ${dirty ? 'dirty' : ''}`} role="status">{busy || (dirty ? `${changes.length} unsaved row(s)` : data ? 'Saved state loaded' : 'Not loaded')}</span></div>
    {error && <div className="alert alert-danger" role="alert">{error}{!data && <button className="btn btn-sm btn-outline-danger ms-3" onClick={() => setLoadAttempt(value => value + 1)}>Retry mapping load</button>}</div>}
    {conflict && <div className="alert alert-warning" role="alert">This mapping changed elsewhere. Local edits are preserved. Reload the saved state before making a new edit.<button className="btn btn-outline-primary ms-3" onClick={() => { if (window.confirm('Reload saved mappings and discard these local unsaved edits?')) setLoadAttempt(value => value + 1); }}>Reload saved mappings</button></div>}
    {notice && <div className="alert alert-info" role="status">{notice}</div>}
    {policyError && <div className="alert alert-warning" role="alert">{policyError}<button className="btn btn-outline-primary ms-2" onClick={() => setPolicyAttempt(value => value + 1)}>Retry policy evaluation</button></div>}
    {data && <>
      <section className="note-card mb-4" aria-label="Semantic candidate retrieval"><div className="d-flex justify-content-between gap-3 flex-wrap"><div><h3>Explore canonical candidates</h3><p>Headers unresolved after Tier 3 receive local candidates. Request AI advice one column at a time, or choose manually.</p></div><button className="btn btn-outline-primary" disabled={!!busy || semanticBusy} onClick={() => void retrieve()}>Retrieve semantic candidates</button></div>{semanticBusy && <p role="status">Retrieving local semantic candidates…</p>}{semanticError && <p className="alert alert-danger" role="alert">{semanticError}</p>}</section>
      <MemorySuggestions result={memory} busy={memoryBusy || !!busy} error={memoryError} resolve={() => void resolve()} canonicalName={canonicalName} apply={() => { setRows(previous => previous.map(row => applyMemorySuggestion(row, memory?.suggestions.find(item => item.source_header_id === row.source_header_id)))); setNotice('Memory suggestions applied to undecided rows as unsaved drafts. Negative suggestions require explicit approval before entering memory.'); }} />
      <div className="mapping-filters">
        <label>Search raw header<input className="form-control form-control-sm" type="search" value={search} onChange={event => setSearch(event.target.value)} /></label>
        <label>Mapped state<select className="form-select form-select-sm" value={mapped} onChange={event => setMapped(event.target.value)}><option value="all">All rows</option><option value="mapped">Mapped / decided</option><option value="unmapped">Unmapped</option></select></label>
        <label>Status filter<select aria-label="Status filter" className="form-select form-select-sm" value={status} onChange={event => setStatus(event.target.value)}><option value="all">All statuses</option>{['eligible', 'needs_review', 'blocked', 'unmapped', 'draft', 'approved', 'rejected', 'no_mapping'].map(value => <option key={value} value={value}>{policyLabel(statusLabel(value))}</option>)}</select></label>
        <label>Standardized column filter<select className="form-select form-select-sm" value={canonical} onChange={event => setCanonical(event.target.value)}><option value="all">All columns</option><option value={NO_MAPPING}>{NO_MAPPING}</option>{data.canonical_columns.map(column => <option key={column.canonical_id} value={column.canonical_id}>{column.canonical_name}</option>)}</select></label>
        <label>LOB target filter<select className="form-select form-select-sm" value={lob} onChange={event => setLob(event.target.value)}><option value="all">All targets</option>{data.lob_targets.map(target => <option key={target.lob_target_id} value={target.lob_target_id}>{target.lob_target_name}</option>)}</select></label>
        <label>Sort rows<select className="form-select form-select-sm" value={sort} onChange={event => setSort(event.target.value)}><option value="position">Source position</option><option value="raw">Raw header</option><option value="canonical">Standardized column</option><option value="lob">LOB target</option><option value="status">Status</option></select></label>
        <button className="btn btn-outline-primary btn-sm align-self-end" aria-label="Toggle sort direction" onClick={() => setDescending(value => !value)}>{descending ? 'Descending ↓' : 'Ascending ↑'}</button>
      </div>
      <div className="mapping-toolbar"><span>{visible.length} of {rows.length} source columns · {selected.length} selected</span><div className="d-flex gap-2 flex-wrap"><button className="btn btn-outline-primary" disabled={!!busy || !selected.some(id => currentGovernance(id)?.policy_outcome === 'eligible')} onClick={bulkApprove}>Approve selected</button><button className="btn btn-primary" disabled={!!busy || !dirty || conflict} onClick={() => void save()}>Save mappings</button><button className="btn btn-outline-primary" disabled={!!busy} onClick={() => void exportSaved('csv')}>Export CSV</button><button className="btn btn-outline-primary" disabled={!!busy} onClick={() => void exportSaved('json')}>Export JSON</button></div></div>
      <p className="mapping-help">Review actions are staged until Save. Bulk approval includes only Eligible rows. Needs Review rows require individual approval. Export includes saved decisions only, across all filters.</p>
      <div className="table-responsive catalogue-panel"><table className="table mapping-table align-middle mb-0"><caption className="visually-hidden">Manual mapping rows, identified by source header ID. Source values and provenance are read-only.</caption><thead><tr>{['Select', 'Raw Col', 'Standardized Col', 'Top-K Candidates', 'LOB Target', 'Tier Used', 'Reasoning', 'Status'].map(name => <th scope="col" key={name}>{name}</th>)}</tr></thead><tbody>
        {visible.map(row => <tr key={row.source_header_id} data-header-id={row.source_header_id} aria-label={`Mapping column ${row.column_letter}`} className={rowChanged(row, originals.find(item => item.source_header_id === row.source_header_id)) ? 'mapping-row-dirty' : ''}>
          <td><input className="form-check-input" type="checkbox" aria-label={`Select mapping ${row.column_letter}`} checked={selected.includes(row.source_header_id)} disabled={currentGovernance(row.source_header_id)?.policy_outcome !== 'eligible' || !!approvalProblem(row)} onChange={event => setSelected(previous => event.target.checked ? [...previous, row.source_header_id] : previous.filter(id => id !== row.source_header_id))} /></td>
          <td className="raw-cell"><span className="column-description">{row.column_letter} · Index {row.column_index}</span><span className="source-raw-value">{rawName(row)}</span><button className="btn btn-link btn-sm d-block px-0" onClick={() => setDetailId(row.source_header_id)}>Details {row.column_letter}</button></td>
          <td><LookupSelect searchable historicalName={canonicalName(row.standardized_col_id, row.source_header_id)} label={`Canonical ${row.column_letter}`} value={row.status === 'no_mapping' || row.memory_negative ? NO_MAPPING : row.standardized_col_id ?? ''} onChange={value => edit(row.source_header_id, 'standardized_col_id', value)} disabled={!!busy} options={[{ id: NO_MAPPING, name: NO_MAPPING }, ...data.canonical_columns.map(column => ({ id: column.canonical_id, name: column.canonical_name, detail: `${column.domain} · ${column.data_type} · ${column.description}` }))]} /></td>
          <td><SemanticCandidates result={semantic?.rows.find(item => item.source_header_id === row.source_header_id)} selectedId={row.accept_semantic || recommendations[row.source_header_id] ? row.standardized_col_id : null} disabled={!!busy || semanticBusy} select={id => selectCandidate(row.source_header_id, id)} noMapping={() => edit(row.source_header_id, 'standardized_col_id', NO_MAPPING)} recommendation={recommendations[row.source_header_id]} reason={() => void reason(row.source_header_id)} reasoningBusy={!!reasoningBusy} reasoningError={reasoningErrors[row.source_header_id]} accept={() => { const result = recommendations[row.source_header_id]; if (result) setRows(previous => previous.map(item => item.source_header_id === row.source_header_id ? acceptRecommendation(item, result) : item)); }} /></td>
          <td><LookupSelect searchable historicalName={lobName(row.lob_target_id, row.source_header_id)} label={`LOB ${row.column_letter}`} value={row.lob_target_id ?? ''} onChange={value => edit(row.source_header_id, 'lob_target_id', value)} disabled={!!busy || row.status === 'no_mapping' || !!row.memory_negative} options={data.lob_targets.map(target => ({ id: target.lob_target_id, name: target.lob_target_name, detail: `LOB: ${target.lob} · ${target.entity ?? 'Unspecified entity'} · ${target.state ?? 'Unspecified state'}` }))} />{row.lob_default_warning && <p className="small text-warning" role="status">{row.lob_default_warning}</p>}</td>
          <td>{memoryTierLabel(row.tier_used)}</td><td>{currentGovernance(row.source_header_id) && <p className="small"><strong>{policyLabel(currentGovernance(row.source_header_id)!.policy_outcome)}</strong> · {currentGovernance(row.source_header_id)!.guardrails.find(item => item.result !== 'pass')?.reason_summary ?? currentGovernance(row.source_header_id)!.confidence_reason}</p>}{row.reasoning_summary}{memory?.suggestions.filter(item => item.source_header_id === row.source_header_id).map(item => <small className="d-block mt-2" key={item.source_header_id}>{item.resolution === 'matched' ? `${memoryTierLabel(item.tier)} suggestion · ${item.decision_kind === 'no_mapping' ? NO_MAPPING : canonicalName(item.standardized_col_id ?? null)} · ${item.evidence?.support_count ?? 1} observation(s)${item.evidence?.structure_overlap_score !== undefined ? ` · overlap ${item.evidence.structure_overlap_score.toFixed(3)}` : ''}` : item.reasoning_summary ?? 'No memory match; manual mapping available.'}</small>)}</td>
          <td><span className={`status-label status-${row.status}`}>{statusLabel(row.status)}</span><div className="mapping-row-actions"><button className="btn btn-outline-primary btn-sm" disabled={!!busy || !canApprove(row)} title={approvalProblem(row) ?? 'Stage approval of this mapping'} onClick={() => review(row.source_header_id, 'approved')}>Approve {row.column_letter}</button><button className="btn btn-outline-danger btn-sm" disabled={!!busy || !!row.memory_negative || !!approvalProblem(row)} onClick={() => review(row.source_header_id, 'rejected')}>Reject {row.column_letter}</button></div>{approvalProblem(row) && <small className="approval-help">{approvalProblem(row)}</small>}</td>
        </tr>)}
      </tbody></table>{!visible.length && <p className="p-4 mb-0">No rows match the current filters.</p>}</div>
      {detail && <section className="mapping-details note-card mt-4" aria-label="Mapping details"><div className="d-flex justify-content-between"><h3>Mapping details · {detail.column_letter}</h3><button className="btn btn-outline-primary btn-sm" onClick={() => setDetailId(null)}>Close details</button></div><dl className="runtime-grid"><dt>Raw Header</dt><dd className="raw-cell">{rawName(detail)}</dd><dt>Normalized Header</dt><dd>{detail.normalized_header || 'Empty'}</dd><dt>Source Column Position</dt><dd>{detail.column_letter} · index {detail.column_index}</dd><dt>Sample Values</dt><dd>{detail.sample_values.length ? <ul>{detail.sample_values.map((sample, index) => <li key={index}>{sample}</li>)}</ul> : 'No samples'}</dd><dt>Inferred Data Type</dt><dd>{detail.inferred_data_type}</dd><dt>Left Neighbor</dt><dd>{detail.neighbor_headers.left === null ? 'None' : detail.neighbor_headers.left || '[Blank]'}</dd><dt>Right Neighbor</dt><dd>{detail.neighbor_headers.right === null ? 'None' : detail.neighbor_headers.right || '[Blank]'}</dd><dt>Current Standardized Column</dt><dd>{detail.status === 'no_mapping' ? NO_MAPPING : canonicalName(detail.standardized_col_id, detail.source_header_id) || 'Unselected'}</dd><dt>Current LOB Target</dt><dd>{lobName(detail.lob_target_id, detail.source_header_id) || 'Unselected'}</dd><dt>Mapping Revision</dt><dd>{detail.revision_number || 'Not saved'}</dd><dt>Saved Catalogue Version</dt><dd>{data.decisions.find(item => item.source_header_id === detail.source_header_id)?.catalogue_version_number ?? 'Not saved'}</dd><dt>Current Status</dt><dd>{statusLabel(detail.status)}</dd><dt>Tier Used</dt><dd>{detail.tier_used ?? 'Not saved'}</dd><dt>Reasoning</dt><dd>{detail.reasoning_summary}</dd></dl><PolicyDetails governance={currentGovernance(detail.source_header_id)} override={value => setRows(previous => previous.map(row => row.source_header_id === detail.source_header_id ? { ...row, rule_overrides: [...(row.rule_overrides ?? []), value] } : row))} /></section>}
    </>}
  </section>;
}
