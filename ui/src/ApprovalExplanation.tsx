import type { SourceHeader } from './ingestionApi';
import type { Governance } from './policyApi';
import type { BulkRow, SheetRun } from './sheetWorkflowApi';

export type ColumnApprovalIssue = { id: string; label: string; reasons: string[] };
export type ApprovalReadiness = { disabled: boolean; messages: string[]; columns: ColumnApprovalIssue[]; retryValidation: boolean };

export function approvalReadiness({ run, rows, headers, canonicalNames, checks, validationLoaded, validationError, busy, dirty, processing, stale, reviewer }: {
  run: SheetRun; rows: BulkRow[]; headers: SourceHeader[]; canonicalNames: Record<string, string>;
  checks: Governance[]; validationLoaded: boolean; validationError: string; busy: string;
  dirty: boolean; processing: boolean; stale: boolean; reviewer: string;
}): ApprovalReadiness {
  const messages: string[] = [];
  const byId = new Map(headers.map(h => [h.source_header_id, h]));
  const label = (id: string) => {
    const h = byId.get(id);
    return h ? `${h.column_letter}: ${h.raw_header || '[Blank]'}` : id;
  };
  const issues = new Map<string, Set<string>>();
  const add = (id: string, reason: string) => issues.set(id, new Set([...(issues.get(id) || []), reason]));
  if (busy) messages.push(busy);
  if (processing) messages.push(`Mapping is ${run.status}: ${run.metrics.processed} of ${run.metrics.total} columns processed. Wait for it to finish.`);
  if (stale) messages.push('This header revision is no longer ready for approval. Open Header Detection, save the current headers, then open their current mapping.');
  if (dirty) messages.push('Save Draft to check your latest changes before approving. Previous saved validation results are hidden until you save.');
  if (!reviewer.trim()) messages.push('Enter a reviewer name.');
  if (!processing) {
    for (const row of rows) {
      if (row.error) add(row.source_header_id, row.error + ' Choose a reviewed mapping or NO_VALID_MAPPING, then Save Draft.');
      const resolved = ['draft', 'approved', 'no_mapping'].includes(row.status) && (row.standardized_col_id || row.decision_kind === 'no_mapping');
      if (!resolved) add(row.source_header_id, 'Choose a canonical or NO_VALID_MAPPING, then Save Draft.');
    }
    if (run.metrics.unresolved > 0 && !dirty) messages.push(`${run.metrics.unresolved} column(s) still need a reviewed decision.`);
  }
  let retryValidation = false;
  if (!processing && !stale && !dirty) {
    const expected = new Set(rows.map(r => r.source_header_id));
    const checked = new Set(checks.map(c => c.source_header_id));
    const complete = checks.length === rows.length && checked.size === expected.size && [...expected].every(id => checked.has(id));
    if (!validationLoaded) messages.push('Checking the saved mapping before approval. Please wait.');
    else if (validationError) {
      messages.push(`Validation could not finish: ${validationError}`);
      retryValidation = true;
    } else if (!complete) {
      messages.push(`Validation is incomplete: ${[...expected].filter(id => checked.has(id)).length} of ${rows.length} columns checked. Retry validation.`);
      retryValidation = true;
    } else {
      for (const check of checks) {
        const row = rows.find(r => r.source_header_id === check.source_header_id);
        for (const guardrail of check.guardrails) {
          // Match the backend sheet approval gate. Informational review results do not block it.
          if (guardrail.result !== 'block' && !(guardrail.result === 'review' && guardrail.overrideable)) continue;
          let reason = guardrail.reason_summary;
          if (guardrail.rule_id === 'duplicate_canonical' && row?.standardized_col_id) {
            const peers = rows.filter(r => r.source_header_id !== row.source_header_id && r.standardized_col_id === row.standardized_col_id);
            if (peers.length) reason = `${canonicalNames[row.standardized_col_id] || row.standardized_col_id} is also selected for ${peers.map(r => label(r.source_header_id)).join('; ')}.`;
          }
          add(check.source_header_id, reason + (guardrail.result === 'review' && guardrail.overrideable
            ? ' Correct the selection, or record why it is intentional in Details, then Save Draft.'
            : ' Open Details and correct the blocked selection, then Save Draft.'));
        }
      }
    }
  }
  const columns = rows.filter(r => issues.has(r.source_header_id)).map(r => ({ id: r.source_header_id, label: label(r.source_header_id), reasons: [...issues.get(r.source_header_id)!] }));
  return { disabled: !!messages.length || !!columns.length, messages, columns, retryValidation };
}

export default function ApprovalExplanation({ readiness, review, retry }: { readiness: ApprovalReadiness; review: (id: string) => void; retry: () => void }) {
  return <aside id="approval-reasons" className={`approval-explanation ${readiness.disabled ? 'approval-unavailable' : 'approval-ready'}`} aria-label="Approval readiness" aria-live="polite">
    <strong>{readiness.disabled ? 'Why approval is disabled' : 'Ready for your approval'}</strong>
    {!readiness.disabled && <p className="mb-0">All saved columns passed the approval checks. Informational warnings can still be reviewed in Details.</p>}
    {!!readiness.messages.length && <ul>{readiness.messages.map(message => <li key={message}>{message}</li>)}</ul>}
    {!!readiness.columns.length && <><p>{readiness.columns.length} affected column(s), including any hidden by your filters:</p><ul className="approval-column-list">{readiness.columns.map(column => <li key={column.id}>
      <button type="button" className="approval-column-link" onClick={() => review(column.id)}>Review {column.label}</button>
      <ul>{column.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>
    </li>)}</ul></>}
    {readiness.retryValidation && <button type="button" className="btn btn-outline-primary" onClick={retry}>Retry validation</button>}
  </aside>;
}
