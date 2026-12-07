import { useEffect, useRef, useState } from 'react';
import type { LobTarget } from './api';
import { getMapping } from './mappingApi';
import type { MappingData } from './mappingApi';
import LookupSelect from './LookupSelect';
import JevEvidence from './JevEvidence';
import ModelCallsDialog from './ModelCallsDialog';
import SemanticCandidates from './SemanticCandidates';
import PolicyDetails from './PolicyDetails';
import ApprovalExplanation, { approvalReadiness } from './ApprovalExplanation';
import type { Recommendation } from './reasoningApi';
import type { Governance } from './policyApi';
import { workspaceLink } from './workspaceRoutes';
import { ensureSheetRun, getSheetCard, getSheetRun, workflowRequest, downloadUrl } from './sheetWorkflowApi';
import type { BulkRow, SheetCard, SheetRun } from './sheetWorkflowApi';
import MetricFilters from './MetricFilters';
import { HeaderDate, MappingSheetDates } from './SheetDates';

const problem = (e: unknown) => e instanceof Error ? e.message : 'Request failed. Retry.';
export const sourceLabel = (source: string) => ({ tier_0: 'Tier 0', tier_1: 'Tier 1', tier_2: 'Tier 2', tier_3: 'Tier 3', jev: 'JEV', slm: 'Qwen / Local Reasoner', manual: 'Manual', needs_review: 'Needs Review' }[source] || source);
const reviewOptions = [
  { value: 'all', label: 'All columns' }, { value: 'needs_review', label: 'Needs review' },
  { value: 'mapped', label: 'Mapped columns' }, { value: 'no_mapping', label: 'No output mapping' },
];
const sourceOptions = ['tier_0', 'tier_1', 'tier_2', 'tier_3', 'jev', 'slm', 'manual'].map(value => ({ value, label: sourceLabel(value) }));
export function RunMetrics({ run }: { run: SheetRun }) {
  return <section className="note-card my-3" aria-label="Mapping metrics"><h2>Mapping metrics · M{run.mapping_revision} · {run.status === 'approved' ? 'Approved snapshot' : 'Draft'}</h2>
    <p>{run.metrics.processed}/{run.metrics.total} processed · {run.metrics.resolved} resolved · {run.metrics.unresolved} unresolved · {run.metrics.failed} processing errors · {run.metrics.no_mapping ?? 0} no-mapping outcomes</p>
    <div className="resolution-bars">{Object.entries(run.metrics.final_sources).map(([source, count]) => <div key={source}><span>{sourceLabel(source)}: {count}</span><meter min={0} max={Math.max(1, run.metrics.total)} value={count} aria-label={`${sourceLabel(source)} count`} /></div>)}</div>
    <p>JEV attempted: {run.metrics.attempts.jev_attempted || 0} · Local model attempted: {run.metrics.attempts.qwen_attempted || 0} · Manual overrides: {run.metrics.attempts.manual_overrides || 0}</p><p>Observed row processing time: p50 {run.metrics.row_duration_ms?.p50?.toFixed(0) ?? "Unavailable"} ms · p95 {run.metrics.row_duration_ms?.p95?.toFixed(0) ?? "Unavailable"} ms</p><p className="small">Final sources count each header once. Attempts include earlier JEV calls before local escalation. Optional models are suggestions; approval is your review.</p>
  </section>;
}

export const retryEligible = (row: BulkRow) => !!row.error || !row.decision_kind || row.decision_kind === 'no_mapping' || row.status === 'needs_review';

export function recommendationFor(row: BulkRow): Recommendation | undefined {
  const provenance = row.provenance_json || {};
  const original = (provenance.original_advice || provenance) as Record<string, unknown>;
  const saved = row.recommendation || original.original_recommendation;
  if (!saved || typeof saved !== 'object') return undefined;
  const value = saved as Recommendation;
  if (!['jev', 'qwen'].includes(value.recommendation_source)) return undefined;
  return { ...value, source_header_id: row.source_header_id, candidates: row.candidates, retrieval_status: 'semantic_retrieved', semantic_index_version_id: null, message: null };
}

export default function BulkMappingReview({ fileId, sheetId, revision, runId = '', onDirtyChange }: {
  fileId: string; sheetId: string; revision: number; runId?: string; onDirtyChange: (dirty: boolean) => void;
}) {
  const [card, setCard] = useState<SheetCard | null>(null);
  const [data, setData] = useState<MappingData | null>(null);
  const [run, setRun] = useState<SheetRun | null>(null);
  const [rows, setRows] = useState<BulkRow[]>([]);
  const [busy, setBusy] = useState('Loading confirmed sheet…');
  const [error, setError] = useState(''); const [notice, setNotice] = useState('');
  const [checks, setChecks] = useState<Governance[]>([]);
  const [validationError, setValidationError] = useState('');
  const [validatedVersion, setValidatedVersion] = useState('');
  const [validationAttempt, setValidationAttempt] = useState(0);
  const [detailFocus, setDetailFocus] = useState(0);
  const detailPanel = useRef<HTMLElement>(null);
  const [search, setSearch] = useState(''); const [filter, setFilter] = useState('all');
  const [sort, setSort] = useState('position');
  const [selected, setSelected] = useState<string[]>([]);
  const [detailId, setDetailId] = useState('');
  const [modelCalls, setModelCalls] = useState<'jev' | 'qwen' | null>(null);
  const [reviewer, setReviewer] = useState('local_user');
  const [attempt, setAttempt] = useState(0);
  const lock = useRef(false);
  const dirty = !!run && JSON.stringify(rows) !== JSON.stringify(run.rows);
  const processing = !!run && ['queued', 'running'].includes(run.status);
  const approved = run?.status === 'approved';
  const autoApproved = approved && run.approval_mode === 'automatic_tier_0';
  const olderMapping = !!run && !!card?.mapping && card.mapping.mapping_revision > run.mapping_revision;
  const stale = !!card && (card.revision !== revision || !card.mapping_enabled || olderMapping);
  const locked = !!busy || processing || approved || stale;
  const headers = run?.approved_snapshot?.headers || data?.headers || [];
  const detail = rows.find(r => r.source_header_id === detailId);
  useEffect(() => { onDirtyChange(dirty); return () => onDirtyChange(false); }, [dirty, onDirtyChange]);
  useEffect(() => {
    const refresh = () => { if (!dirty && !lock.current) setAttempt(n => n + 1); };
    window.addEventListener('hashchange', refresh);
    window.addEventListener('focus', refresh);
    return () => { window.removeEventListener('hashchange', refresh); window.removeEventListener('focus', refresh); };
  }, [dirty]);
  function loaded(value: SheetRun) { setRun(value); setRows(value.rows); }
  useEffect(() => {
    let cancelled = false; setBusy('Loading confirmed sheet…'); setError('');
    void (async () => {
      const state = await getSheetCard(fileId, sheetId);
      if (cancelled) return;
      setCard(state);
      if (!runId && (!state.mapping_enabled || state.revision !== revision)) throw new Error('Save Header for this current sheet revision before mapping.');
      const mapping = runId ? await workflowRequest<MappingData>(`files/${fileId}/sheets/${sheetId}/mapping`) : await getMapping(fileId, sheetId);
      const value = runId ? await getSheetRun(runId) : await ensureSheetRun(state);
      if (runId && ['queued', 'running'].includes(value.status) && state.mapping_enabled && state.revision === revision) void ensureSheetRun(state).catch(e => { if (!cancelled) setError(problem(e)); });
      if (value.source_sheet_id !== sheetId || value.config.file_id !== fileId || value.extraction_revision !== revision) throw new Error('This mapping link belongs to another sheet or header revision.');
      if (cancelled) return;
      const editRequested = runId && new URLSearchParams(window.location.hash.split('?')[1]).get('edit') === '1';
      const runUrl = `${workspaceLink('mapping', fileId, sheetId, revision)}&run=${value.run_id}`;
      setData(mapping);
      loaded(value);
      // Consume the notification action before requesting a draft so it cannot replay on navigation.
      window.history.replaceState(null, '', runUrl);
      if (!editRequested || value.status !== 'approved' || value.approval_mode !== 'automatic_tier_0'
          || !state.mapping_enabled || state.revision !== revision || state.mapping?.run_id !== value.run_id) return;
      lock.current = true;
      setBusy('Creating editable draft…');
      try {
        const draft = await ensureSheetRun(state, 'edit', value.run_id);
        if (!cancelled) {
          setNotice('Editable draft opened. The original approval stays in Past Mappings.');
          window.location.replace(`${workspaceLink('mapping', fileId, sheetId, revision)}&run=${draft.run_id}`);
        }
      } finally { lock.current = false; }
    })().catch(e => { if (!cancelled) setError(problem(e)); }).finally(() => { if (!cancelled) setBusy(''); });
    return () => { cancelled = true; };
  }, [fileId, sheetId, revision, runId, attempt]);
  useEffect(() => {
    if (!processing || !run || !card) return;
    let cancelled = false;
    let timer: number;
    const runId = run.run_id;
    async function poll() {
      try {
        const value = await getSheetRun(runId);
        if (!cancelled) {
          loaded(value);
          if (value.status === 'running' || value.status === 'queued') {
            timer = window.setTimeout(poll, 2000);
          }
        }
      } catch {
        if (!cancelled) timer = window.setTimeout(poll, 3000);
      }
    }
    timer = window.setTimeout(poll, 2000);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [processing, run?.run_id, card]);
  useEffect(() => {
    if (!run || processing || stale) return;
    const controller = new AbortController(); setValidationError(''); setChecks([]); setValidatedVersion('');
    const version = `${run.run_id}:${run.edit_version}`;
    workflowRequest<Governance[]>(`sheet-runs/${run.run_id}/validation`, undefined, 'GET', controller.signal)
      .then(value => { if (!controller.signal.aborted) { setChecks(value); setValidatedVersion(version); } })
      .catch(e => { if (!controller.signal.aborted) { setValidationError(problem(e)); setValidatedVersion(version); } });
    return () => controller.abort();
  }, [run?.run_id, run?.edit_version, processing, stale, validationAttempt]);
  function openDetails(id: string, reveal = false) {
    if (reveal) { setSearch(''); setFilter('all'); }
    setDetailId(id); setDetailFocus(n => n + 1);
  }
  useEffect(() => {
    if (!detailId || !detailFocus) return;
    detailPanel.current?.scrollIntoView?.({ block: 'start' });
    detailPanel.current?.focus({ preventScroll: true });
  }, [detailId, detailFocus]);
  const vectorRequests = useRef<Record<string, number>>({});
  async function resolveVector(id: string, canonical: string, occurrence?: number) {
    const sequence = (vectorRequests.current[id] || 0) + 1; vectorRequests.current[id] = sequence;
    try {
      const target = await workflowRequest<LobTarget>(`files/${fileId}/sheets/${sheetId}/vector-target`, { source_header_id: id, canonical_id: canonical, expected_revision: revision, ...(occurrence !== undefined ? { occurrence } : {}) });
      if (vectorRequests.current[id] !== sequence) return;
      setData(previous => previous ? { ...previous, lob_targets: [...previous.lob_targets.filter(t => t.lob_target_id !== target.lob_target_id), target] } : previous);
      setRows(previous => previous.map(r => r.source_header_id === id && r.standardized_col_id === canonical ? { ...r, lob_target_id: target.lob_target_id, lob_target_name: target.lob_target_name, error: null, status: 'draft' } : r));
    } catch (e) { if (vectorRequests.current[id] === sequence) setRows(previous => previous.map(r => r.source_header_id === id && r.standardized_col_id === canonical ? { ...r, lob_target_id: null, error: problem(e), status: 'needs_review' } : r)); }
  }
  function edit(id: string, canonical: string) {
    vectorRequests.current[id] = (vectorRequests.current[id] || 0) + 1;
    const noMap = canonical === 'NO_VALID_MAPPING';
    const column = data?.canonical_columns.find(c => c.canonical_id === canonical);
    setRows(previous => previous.map(r => r.source_header_id === id ? { ...r, standardized_col_id: noMap ? null : canonical || null, lob_target_id: noMap || column?.field_type === 'vector' ? null : column?.default_lob_target_id || null, lob_target_name: null, decision_kind: noMap ? 'no_mapping' : canonical ? 'mapping' : null, tier_used: 'manual', status: 'draft', error: column?.field_type === 'vector' ? 'Resolving vector occurrence…' : null, rule_overrides: [] } : r));
    if (column?.field_type === 'vector') void resolveVector(id, canonical);
  }
  async function save() {
    if (!run || lock.current) return;
    lock.current = true; setBusy('Saving draft…'); setError('');
    try {
      const value = await workflowRequest<SheetRun>(`sheet-runs/${run.run_id}`, { edit_version: run.edit_version, edits: rows.map(r => ({ source_header_id: r.source_header_id, standardized_col_id: r.standardized_col_id, lob_target_id: r.lob_target_id, no_mapping: r.decision_kind === 'no_mapping', rule_overrides: r.rule_overrides || [], conflict_resolution: r.conflict_resolution || '' })) }, 'PUT');
      loaded(value); setNotice('Draft saved. No approval has been recorded.');
    } catch (e) { setError(problem(e)); } finally { lock.current = false; setBusy(''); }
  }
  async function newRevision(action: 'edit' | 'rerun') {
    if (!run || !card || lock.current || !window.confirm(action === 'rerun' ? 'Create a new mapping run? This may call the configured providers. Previous results stay in history.' : 'Create a new editable draft from this approved snapshot?')) return;
    lock.current = true; setBusy('Creating revision…'); setError('');
    try { const value = await ensureSheetRun(card, action, run.run_id); loaded(value); onDirtyChange(false); window.location.hash = `${workspaceLink('mapping', fileId, sheetId, revision)}&run=${value.run_id}`; setNotice('New mapping revision created. Earlier approval remains unchanged.'); }
    catch (e) { setError(problem(e)); } finally { lock.current = false; setBusy(''); }
  }
  async function retryAI(ids: string[]) {
    if (!run || lock.current || dirty || !ids.length || !window.confirm(`Retry AI for ${ids.length} column(s)? This creates a new revision and may use paid JEV calls, then Qwen if needed. Other saved choices stay unchanged. Approved memory and safety checks still apply.`)) return;
    lock.current = true; setBusy('Creating selective AI retry…'); setError('');
    try {
      const value = await workflowRequest<SheetRun>(`sheet-runs/${run.run_id}/retry`, { edit_version: run.edit_version, header_ids: ids });
      loaded(value); onDirtyChange(false);
      window.location.hash = `${workspaceLink('mapping', fileId, sheetId, revision)}&run=${value.run_id}`;
      setNotice('Retry queued for the requested columns. Other saved choices were kept.');
    } catch (e) { setError(problem(e)); } finally { lock.current = false; setBusy(''); }
  }
  async function approve() {
    if (!run || lock.current || dirty) return;
    const noMap = rows.filter(r => r.decision_kind === 'no_mapping').length;
    if (!window.confirm(`Approve ${card?.display_filename}, sheet ${card?.sheet_name}, H${revision}/M${run.mapping_revision}? Review all ${rows.length} headers: ${noMap} no-mapping, ${run.metrics.attempts.manual_overrides || 0} manual corrections, ${run.metrics.unresolved} unresolved. This is one approval for the entire sheet, including visible warnings.`)) return;
    lock.current = true; setBusy('Validating and approving entire sheet…'); setError('');
    try { loaded(await workflowRequest<SheetRun>(`sheet-runs/${run.run_id}/approve`, { edit_version: run.edit_version, reviewer, attested: true })); setNotice('Entire sheet approved. Its saved snapshot and exports are immutable.'); }
    catch (e) { setError(problem(e)); } finally { lock.current = false; setBusy(''); }
  }
  const captureButtons = (['jev', 'qwen'] as const).map(provider => <button key={provider} className="btn btn-outline-primary" disabled={!!busy || processing} onClick={() => setModelCalls(provider)}>{provider.toUpperCase()} prompts &amp; responses</button>);
  const validationLoaded = !!run && validatedVersion === `${run.run_id}:${run.edit_version}`;
  const readiness = run ? approvalReadiness({ run, rows, headers,
    canonicalNames: Object.fromEntries((data?.canonical_columns || []).map(c => [c.canonical_id, c.canonical_name])),
    checks: validationLoaded ? checks : [], validationLoaded, validationError: validationLoaded ? validationError : '',
    busy, dirty, processing, stale, reviewer,
  }) : null;
  const reviewIds = new Set(readiness?.columns.map(column => column.id));
  const rawById = new Map(headers.map(header => [header.source_header_id, header.raw_header]));
  const rawHeader = (row: BulkRow) => rawById.get(row.source_header_id) || '';
  const matchingSearch = rows.filter(row => rawHeader(row).toLowerCase().includes(search.trim().toLowerCase()));
  function matchesReview(row: BulkRow, value: string) {
    if (value === 'all') return true;
    const needsReview = !approved && (row.status === 'needs_review' || !!row.error || !row.decision_kind || reviewIds.has(row.source_header_id));
    if (value === 'needs_review') return needsReview;
    if (value === 'mapped') return !needsReview && row.decision_kind === 'mapping';
    if (value === 'no_mapping') return !needsReview && row.decision_kind === 'no_mapping';
    return row.tier_used === value;
  }
  const visible = matchingSearch.filter(row => matchesReview(row, filter));
  if (sort === 'raw') visible.sort((a, b) => rawHeader(a).localeCompare(rawHeader(b)));
  return <>
    <a className="btn btn-outline-primary mb-3" href={workspaceLink('mapping')}>Back to sheets to map</a>
    <h1>Map Columns</h1>
    {card && <section className="file-summary"><div><strong>{card.display_filename}</strong><p>Parent: {card.parent_filename} · Sheet: {card.sheet_name} · H{revision} / M{run?.mapping_revision || '…'}</p><p className="small mb-2">Roster ID <strong>{card.roster_id || 'Not recorded'}</strong></p>{run ? <MappingSheetDates mapping={run} /> : <HeaderDate card={card} />}</div></section>}
    {busy && <p role="status">{busy}</p>}{error && <div className="alert alert-danger" role="alert">{error}<button className="btn btn-outline-danger ms-2" onClick={() => { if (!dirty || window.confirm('Discard local edits and reload?')) setAttempt(x => x + 1); }}>Reload saved state</button></div>}
    {notice && <p role="status" className="alert alert-info">{notice}</p>}
    {autoApproved && <section role="status" className="alert alert-success"><strong>Auto-approved (Tier 0).</strong> All {run.metrics.total} columns reused exact, previously approved decisions. Your mapping exports are ready.</section>}
    {stale && <p className="alert alert-warning">{olderMapping ? 'A newer mapping exists for this sheet. Open Map Columns to continue with the latest version.' : 'This is an older or unconfirmed header revision. To work on the latest revision, open Review Headers and save the current headers.'}</p>}
    {processing && <section className="note-card" role="status"><strong>Mapping run {run?.status}: {run?.metrics.processed}/{run?.metrics.total}</strong><progress value={run?.metrics.processed} max={run?.metrics.total} /><p>You can leave and reopen this run. Results are checkpointed; refresh does not restart completed inference.</p></section>}
    {run && <><RunMetrics run={run} />
      <MetricFilters label="Column review filters" items={matchingSearch} options={reviewOptions} value={filter} onChange={setFilter} matches={matchesReview} />
      <div className="mapping-filters"><label>Search columns<input className="form-control" value={search} onChange={e => setSearch(e.target.value)} /></label><label>Review filter<select aria-label="Review filter" className="form-select" value={filter} onChange={e => setFilter(e.target.value)}>{[...reviewOptions, ...sourceOptions].map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label><label>Sort rows<select className="form-select" value={sort} onChange={e => setSort(e.target.value)}><option value="position">Source position</option><option value="raw">Raw header</option></select></label></div>
      <div className="mapping-toolbar"><span>{visible.length} of {rows.length} headers · {selected.length} selected · {approved ? 'Approved snapshot' : dirty ? 'Unsaved changes' : 'Saved draft'}</span>{approved && <div className="workspace-actions"><button className="btn btn-primary" disabled={!!busy || stale} onClick={() => void newRevision('edit')}>Edit Mapping</button><button className="btn btn-outline-primary" disabled={!!busy || stale} onClick={() => void newRevision('rerun')}>Re-run Mapping</button></div>}</div>
      {validationError && <p className="alert alert-warning" role="alert">Validation unavailable: {validationError}</p>}
      <div className="table-responsive catalogue-panel"><table className="table mapping-table align-middle mb-0"><caption className="visually-hidden">Review every confirmed header before approving the sheet once.</caption><thead><tr>{['Select', 'Raw Col', 'Standard Column', 'Top-K Candidates', 'LOB Target', 'Tier Used', 'Reasoning', 'Status'].map(t => <th key={t}>{t}</th>)}</tr></thead><tbody>{visible.map(row => {
        const h = headers.find(h => h.source_header_id === row.source_header_id);
        const label = h?.column_letter || row.source_header_id;
        const target = data?.lob_targets.find(t => t.lob_target_id === row.lob_target_id);
        const approvalIssue = !approved ? readiness?.columns.find(c => c.id === row.source_header_id) : undefined;
        return <tr key={row.source_header_id} className={approvalIssue ? 'mapping-approval-blocked' : undefined} aria-describedby={approvalIssue ? `approval-row-${row.source_header_id}` : undefined} aria-label={`Mapping column ${label}`}><td><input type="checkbox" aria-label={`Select mapping ${label}`} checked={selected.includes(row.source_header_id)} onChange={e => setSelected(s => e.target.checked ? [...s, row.source_header_id] : s.filter(id => id !== row.source_header_id))} /></td>
          <td className="raw-cell"><small>{label}</small><div>{h?.raw_header || '[Blank]'}</div>{approvalIssue && <span className="approval-row-badge">Approval needs attention</span>}<button className="btn btn-link btn-sm" onClick={() => openDetails(row.source_header_id)}>Details {label}</button>{!approved && retryEligible(row) && <button className="btn btn-outline-primary btn-sm" disabled={locked || dirty} title={dirty ? 'Save Draft before retrying AI.' : 'Retry this unresolved/no-mapping column in a new revision.'} onClick={() => void retryAI([row.source_header_id])}>Retry AI {label}</button>}</td>
          <td><LookupSelect searchable label={`Standard column ${label}`} value={row.decision_kind === 'no_mapping' ? 'NO_VALID_MAPPING' : row.standardized_col_id || ''} disabled={locked} onChange={value => edit(row.source_header_id, value)} options={[{ id: 'NO_VALID_MAPPING', name: 'NO_VALID_MAPPING' }, ...(data?.canonical_columns || []).map(c => ({ id: c.canonical_id, name: c.canonical_name, detail: c.description }))]} /></td>
          <td><SemanticCandidates result={{ source_header_id: row.source_header_id, retrieval_status: row.candidates.length ? 'semantic_retrieved' : 'semantic_unavailable', candidates: row.candidates, semantic_index_version_id: null, message: row.error || 'No retrieval needed or available.' }} selectedId={row.standardized_col_id} recommendation={recommendationFor(row)} disabled={locked} select={id => edit(row.source_header_id, id)} noMapping={() => edit(row.source_header_id, 'NO_VALID_MAPPING')} /></td>
          <td><LookupSelect searchable label={`LOB ${label}`} value={row.lob_target_id || ''} disabled={locked || !row.standardized_col_id} historicalName={row.lob_target_name || target?.lob_target_name} onChange={value => setRows(rs => rs.map(r => r.source_header_id === row.source_header_id ? { ...r, lob_target_id: value || null, lob_target_name: data?.lob_targets.find(t => t.lob_target_id === value)?.lob_target_name || null, tier_used: 'manual', error: null, status: 'draft', rule_overrides: [] } : r))} options={(data?.lob_targets || []).filter(t => { const c = data?.canonical_columns.find(c => c.canonical_id === row.standardized_col_id); return c?.field_type === 'vector' ? t.vector_canonical_id === c.canonical_id : c?.allowed_lob_target_ids?.includes(t.lob_target_id) || t.lob_target_id === c?.default_lob_target_id; }).map(t => ({ id: t.lob_target_id, name: t.lob_target_name })).concat(row.lob_target_id && row.lob_target_name && !data?.lob_targets.some(t => t.lob_target_id === row.lob_target_id) ? [{ id: row.lob_target_id, name: row.lob_target_name }] : [])} />{data?.canonical_columns.find(c => c.canonical_id === row.standardized_col_id)?.field_type === 'vector' ? <label className="d-block small mt-2">Vector occurrence<input aria-label={`Vector occurrence ${label}`} className="form-control" type="number" min="1" step="1" disabled={locked} defaultValue={target?.vector_occurrence || row.lob_target_name?.match(/_(\d+)$/)?.[1] || ''} key={`${row.standardized_col_id}-${row.lob_target_id}`} onBlur={e => { const value = Number(e.target.value); if (e.target.value && Number.isSafeInteger(value) && value > 0 && row.standardized_col_id) void resolveVector(row.source_header_id, row.standardized_col_id, value); }} /><small>Uses the numbered target; enter a number if the header is ambiguous.</small></label> : <small className="d-block">The standard column sets the default. Choose an allowed alternative if needed.</small>}</td><td>{sourceLabel(row.tier_used)}</td><td>{row.reasoning_summary}<JevEvidence row={row} />{row.error && <p className="text-danger">{row.error}</p>}{approvalIssue && <ul id={`approval-row-${row.source_header_id}`} className="approval-row-reasons">{approvalIssue.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>}</td><td>{approved ? 'Approved' : row.status === 'needs_review' ? 'Needs Review' : row.decision_kind === 'no_mapping' ? 'NO_VALID_MAPPING · Draft' : 'Draft'}</td></tr>;
      })}</tbody></table></div>
      {detail && <section ref={detailPanel} tabIndex={-1} className="note-card mt-3" aria-label="Mapping details"><button className="btn btn-link" onClick={() => setDetailId('')}>Close details</button><h2>Mapping details</h2><p><strong>Column {headers.find(h => h.source_header_id === detail.source_header_id)?.column_letter}: {headers.find(h => h.source_header_id === detail.source_header_id)?.raw_header}</strong></p><pre className="provenance-json">{JSON.stringify({ header: headers.find(h => h.source_header_id === detail.source_header_id), provenance: detail.provenance_json }, null, 2)}</pre>
        {(detail.memory_conflict || checks.find(c => c.source_header_id === detail.source_header_id)?.guardrails.some(g => g.rule_id === 'memory_conflict' && g.result === 'block')) && !approved && <label>Memory conflict resolution reason<textarea className="form-control" value={detail.conflict_resolution || ''} onChange={e => setRows(rs => rs.map(r => r.source_header_id === detail.source_header_id ? { ...r, conflict_resolution: e.target.value } : r))} /></label>}
        <PolicyDetails governance={checks.find(c => c.source_header_id === detail.source_header_id)} autoApproved={autoApproved} override={override => setRows(rs => rs.map(r => r.source_header_id === detail.source_header_id ? { ...r, rule_overrides: [...(r.rule_overrides || []).filter(o => o.rule_id !== override.rule_id), override] } : r))} />
      </section>}
      {!approved && <section className="note-card mt-3"><p>Review all headers, resolve blockers, then approve the entire sheet. Uncalibrated scores never auto-approve a mapping.</p><label>Reviewer<input className="form-control" maxLength={120} value={reviewer} onChange={e => setReviewer(e.target.value)} /></label><div className="approval-action-layout mt-3"><div className="mapping-action-bar" aria-label="Mapping actions"><button className="btn btn-primary" disabled={locked || !dirty} onClick={() => void save()}>Save Draft</button><button className="btn btn-success" disabled={!readiness || readiness.disabled} aria-describedby="approval-reasons" onClick={() => void approve()}>Approve File Mapping</button><button className="btn btn-outline-primary" disabled={!!busy || processing || stale || dirty} onClick={() => void newRevision('rerun')}>Re-run Mapping</button><button className="btn btn-outline-primary" disabled={locked || dirty || !rows.some(retryEligible)} onClick={() => void retryAI(rows.filter(retryEligible).map(r => r.source_header_id))}>Retry unresolved AI</button>{captureButtons}</div>{readiness && <ApprovalExplanation readiness={readiness} review={id => openDetails(id, true)} retry={() => setValidationAttempt(n => n + 1)} />}</div></section>}
      {approved && <section className="note-card mt-3"><p>Approved by {run.approved_by} at {run.approved_at}. Earlier exports remain unchanged after edits.</p><div className="workspace-actions">{captureButtons}{['xlsx', 'json'].map(format => <a key={format} className="btn btn-outline-primary" href={downloadUrl(`sheet-runs/${run.run_id}/export?format=${format}`)} download>Mapping {format === 'xlsx' ? 'Excel' : 'JSON'}</a>)}</div></section>}
      {modelCalls && <ModelCallsDialog key={`${run.run_id}-${modelCalls}`} runId={run.run_id} provider={modelCalls} close={() => setModelCalls(null)} />}
    </>}
  </>;
}
