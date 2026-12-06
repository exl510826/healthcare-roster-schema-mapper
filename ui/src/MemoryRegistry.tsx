import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import type { CanonicalColumn, LobTarget } from './api';
import { useApi } from './useApi';
import { catalogueRequest } from './catalogueApi';
import type { RegistryEntry, StagingInput } from './memoryApi';
import { MetricFilterCards } from './MetricFilters';

const empty = (): StagingInput => ({ normalized_header: '', canonical_id: null, lob_target_id: null, decision_kind: 'mapping', lob: null, state: null, provider_name: null, reasoning_summary: '' });
type Entries = { items: RegistryEntry[]; total: number; status_counts?: Record<string, number> };
const statuses = ['pending', 'approved', 'rejected'];

export default function MemoryRegistry() {
  const [kind, setKind] = useState<'staging' | 'registry'>('staging');
  const [reviewStatus, setReviewStatus] = useState('pending');
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Entries | null>(null);
  const [loading, setLoading] = useState(true);
  const [mutating, setMutating] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [form, setForm] = useState<StagingInput>(empty);
  const columns = useApi<CanonicalColumn[]>('canonical-columns').result;
  const targets = useApi<LobTarget[]>('lob-targets').result;
  const canonicalName = (id: string | null) => id ? (columns.state === 'success' ? columns.data.find(item => item.canonical_id === id)?.canonical_name : null) ?? id : 'NO_VALID_MAPPING';
  const lobName = (id: string | null) => id ? (targets.state === 'success' ? targets.data.find(item => item.lob_target_id === id)?.lob_target_name : null) ?? id : '—';
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError('');
    const query = new URLSearchParams({ page: String(page), page_size: '20' });
    if (kind === 'staging' && reviewStatus) query.set('review_status', reviewStatus);
    catalogueRequest<Entries>(`tier3/${kind}?${query}`, { signal: controller.signal }).then(result => { if (!controller.signal.aborted) setData(result); })
      .catch(error => { if (!controller.signal.aborted) setError(error.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [kind, reviewStatus, page, attempt]);
  async function mutate(path: string, payload?: StagingInput) {
    setMutating(true); setError(''); setNotice('');
    try {
      await catalogueRequest(path, { method: 'POST', ...(payload ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) } : {}) });
      if (payload) setForm(empty());
      if (path.endsWith('/return-to-staging')) {
        setKind('staging'); setReviewStatus('pending'); setPage(1);
        setNotice('Entry moved back to Pending. Tier 3 will stop using it.');
      } else setNotice(payload ? 'Manual entry staged for human review.' : 'Review action saved with its audit event.');
      setAttempt(value => value + 1);
    } catch (error) { setError(error instanceof Error ? error.message : 'Review failed. Reload and retry.'); }
    finally { setMutating(false); }
  }
  function stage(event: FormEvent) { event.preventDefault(); void mutate('tier3/staging', form); }
  const counts = data?.status_counts;
  const options = [
    { value: '', label: 'All staged entries', count: counts ? Object.values(counts).reduce((sum, value) => sum + value, 0) : null },
    ...statuses.map(value => ({ value, label: value[0].toUpperCase() + value.slice(1), count: counts ? counts[value] ?? 0 : null })),
  ];
  return <section className="note-card mt-4" aria-label="Tier 3 memory registry">
    <h2>Tier 3 curated memory</h2><p>Approve a staged entry to make it available for mapping. Production can hold one entry per normalized header across all versions.</p>
    <div className="d-flex flex-wrap gap-2 justify-content-between mb-3">
      <div className="d-flex flex-wrap gap-2" role="group" aria-label="Memory registry views">{(['staging', 'registry'] as const).map(value => <button className={`btn ${kind === value ? 'btn-primary' : 'btn-outline-primary'}`} key={value} aria-pressed={kind === value} onClick={() => { setKind(value); setPage(1); }}>{value === 'staging' ? 'Staging entries' : 'Production registry'}</button>)}</div>
      {kind === 'staging' && <a className="btn btn-outline-primary" href="/api/tier3/staging/export" download="tier3-staging.csv">Download all staging rows (CSV)</a>}
    </div>
    {kind === 'staging' && <MetricFilterCards label="Staging review filters" options={options} value={reviewStatus} onChange={value => { setReviewStatus(value); setPage(1); }} />}
    {loading && <p role="status">Loading memory registry…</p>}
    {error && <div className="alert alert-danger" role="alert">{error}<button className="btn btn-sm btn-outline-danger ms-3" onClick={() => setAttempt(value => value + 1)}>Retry memory list</button></div>}
    {notice && <p role="status" className="alert alert-info">{notice}</p>}
    {!loading && data && <><div className="table-responsive"><table className="table align-middle memory-registry-table"><caption>{kind === 'staging' ? 'Tier 3 staging entries' : 'Tier 3 production registry'}</caption><thead><tr>{['Normalized Header', 'Proposed Standard Column', 'LOB Target', 'Scope', 'Evidence / Discovery', 'Review Status', 'Created At', 'Actions'].map(label => <th key={label}>{label}</th>)}</tr></thead><tbody>{data.items.map(item => <tr key={item.tier3_staging_id ?? item.tier3_mapping_id}>
      <td>{item.normalized_header}</td><td>{canonicalName(item.canonical_id)}</td><td>{lobName(item.lob_target_id)}</td><td>{[item.lob, item.state, item.provider_name].filter(Boolean).join(' · ') || 'Global'}<small className="d-block">{item.output_schema_id?.match(/_V(\d+)$/i)?.[0].slice(1) ?? 'Legacy'}</small></td><td>{item.discovered_by ?? 'Human reviewed'}{item.decision_source && <strong className="d-block small">{item.decision_source === 'jev' ? 'JEV' : 'Qwen'} · {item.model_name ?? item.jev_model}</strong>}{item.occurrence_count !== undefined && <small className="d-block">Occurrences: {item.occurrence_count}{item.candidate_rank ? ` · Candidate rank ${item.candidate_rank}` : ''}</small>}<p className="small mb-0">{item.reasoning_summary}</p></td><td>{item.review_status ?? (item.active ? 'active' : 'inactive')}</td><td>{new Date(item.created_at + (item.created_at.endsWith('Z') ? '' : 'Z')).toLocaleString()}</td><td><div className="d-flex flex-wrap gap-2">{kind === 'staging' && item.review_status === 'pending' && <><button className="btn btn-sm btn-outline-primary" disabled={mutating || loading} onClick={() => void mutate(`tier3/staging/${item.tier3_staging_id}/approve`)}>Approve entry</button><button className="btn btn-sm btn-outline-danger" disabled={mutating || loading} onClick={() => void mutate(`tier3/staging/${item.tier3_staging_id}/reject`)}>Reject entry</button></>}{kind === 'registry' && <button className="btn btn-sm btn-outline-primary" disabled={mutating || loading} onClick={() => void mutate(`tier3/registry/${item.tier3_mapping_id}/${item.active ? 'deactivate' : 'activate'}`)}>{item.active ? 'Deactivate entry' : 'Activate entry'}</button>}
        {item.tier3_mapping_id && (kind === 'registry' || item.review_status === 'approved') && <button className="btn btn-sm btn-outline-secondary" disabled={mutating || loading} onClick={() => void mutate(`tier3/registry/${item.tier3_mapping_id}/return-to-staging`)}>Move back to staging</button>}
      </div></td>
    </tr>)}</tbody></table></div>{!data.items.length && <p>No memory entries match these filters.</p>}
      <div className="d-flex gap-3 align-items-center"><button className="btn btn-sm btn-outline-primary" disabled={loading || page === 1} onClick={() => setPage(value => value - 1)}>Previous memory page</button><span>Page {page} · {data.total} entries</span><button className="btn btn-sm btn-outline-primary" disabled={loading || page * 20 >= data.total} onClick={() => setPage(value => value + 1)}>Next memory page</button></div></>}
    <details className="mt-4"><summary>Stage a manual registry candidate</summary><form onSubmit={stage} className="mt-3"><div className="mapping-filters">
      <label>Header<input className="form-control" aria-label="Staging header" required maxLength={2000} value={form.normalized_header} onChange={event => setForm({ ...form, normalized_header: event.target.value })} /></label>
      <label>Decision kind<select className="form-select" aria-label="Staging decision kind" value={form.decision_kind} onChange={event => setForm({ ...form, decision_kind: event.target.value as StagingInput['decision_kind'], canonical_id: null, lob_target_id: null })}><option value="mapping">Mapping</option><option value="no_mapping">NO_VALID_MAPPING</option></select></label>
      {form.decision_kind === 'mapping' && <><label>Standard column<select className="form-select" aria-label="Staging standard column" required value={form.canonical_id ?? ''} onChange={event => setForm({ ...form, canonical_id: event.target.value })}><option value="">Choose a standard column</option>{columns.state === 'success' && columns.data.map(item => <option key={item.canonical_id} value={item.canonical_id}>{item.canonical_name}</option>)}</select></label><label>LOB target<select className="form-select" aria-label="Staging LOB target" required value={form.lob_target_id ?? ''} onChange={event => setForm({ ...form, lob_target_id: event.target.value })}><option value="">Choose LOB target</option>{targets.state === 'success' && targets.data.map(item => <option key={item.lob_target_id} value={item.lob_target_id}>{item.lob_target_name}</option>)}</select></label></>}
      {(['lob', 'state', 'provider_name'] as const).map(field => <label key={field}>{field === 'provider_name' ? 'Provider scope' : `${field.toUpperCase()} scope`}<input className="form-control" aria-label={`Staging ${field} scope`} maxLength={80} value={form[field] ?? ''} onChange={event => setForm({ ...form, [field]: event.target.value || null })} /></label>)}
      <label>Reasoning summary<input className="form-control" aria-label="Staging reasoning summary" required maxLength={500} value={form.reasoning_summary ?? ''} onChange={event => setForm({ ...form, reasoning_summary: event.target.value })} /></label>
    </div><p className="small">Leave scope empty for global knowledge. Scope narrows through LOB, state, then provider.</p><button className="btn btn-primary" type="submit" disabled={mutating}>Create staging entry</button></form></details>
  </section>;
}
