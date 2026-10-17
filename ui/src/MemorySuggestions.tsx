import { memoryTierLabel } from './memoryApi';
import type { MemoryResult } from './memoryApi';

export default function MemorySuggestions({ result, busy, error, resolve, apply, canonicalName }: {
  result: MemoryResult | null; busy: boolean; error: string; resolve: () => void; apply: () => void; canonicalName: (id: string | null) => string;
}) {
  return <section className="note-card mb-4" aria-label="Mapping memory suggestions">
    <div className="d-flex flex-wrap justify-content-between gap-3"><div><h3>Reuse approved mapping knowledge</h3><p>Resolve memory, review the evidence, then apply suggestions to undecided rows. Save and approval remain explicit.</p></div>
      <div className="d-flex gap-2 align-self-start flex-wrap"><button className="btn btn-outline-primary" disabled={busy} onClick={resolve}>Resolve memory</button><button className="btn btn-outline-primary" disabled={busy || !result?.suggestions.some(item => item.resolution === 'matched')} onClick={apply}>Apply Memory Suggestions</button></div></div>
    {busy && <p role="status">Resolving deterministic memory…</p>}
    {error && <p className="alert alert-danger" role="alert">{error}</p>}
    {result && <><p className="small">Filename context: {result.context.filename_parse_status === 'parsed' ? [result.context.lob, result.context.state, result.context.roster_id, result.context.provider_name].join(' · ') : 'Invalid or ambiguous filename; Tier 1 skipped.'}</p>
      <div className="d-flex flex-wrap gap-3 mb-3" aria-label="Memory summary">{Object.entries(result.summary).map(([key, count]) => <span className="badge text-bg-light border" key={key}>{key.startsWith('tier_') ? memoryTierLabel(key) : key === 'conflicts' ? 'Conflicts' : 'Unresolved'}: {count}</span>)}</div>
      <p className="small text-secondary mb-0">Support counts and overlap scores are evidence. Suggestions carry no model confidence.</p>
      {result.suggestions.filter(item => item.resolution === 'conflict').map(item => <p role="alert" className="alert alert-warning mt-3 mb-0" key={item.source_header_id}>Memory conflict — manual review required · {memoryTierLabel(item.tier)} · {item.evidence?.support_count} observations · {item.outcomes?.map(outcome => outcome.decision_kind === 'no_mapping' ? 'NO_VALID_MAPPING' : canonicalName(outcome.canonical_id)).join(' / ')}</p>)}
    </>}
  </section>;
}
