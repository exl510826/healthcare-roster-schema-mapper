import { useState } from 'react';
import type { Governance, RuleOverride } from './policyApi';
import { policyLabel } from './policyApi';

export default function PolicyDetails({ governance, override, autoApproved = false }: { governance?: Governance; override: (value: RuleOverride) => void; autoApproved?: boolean }) {
  const [rule, setRule] = useState('');
  const [reason, setReason] = useState('');
  if (autoApproved) return <section aria-label="Policy details">
    <h4>Auto-approved (Tier 0)</h4>
    <p>Every column reused an exact approved decision. Manual review checks were not required.</p>
  </section>;
  if (!governance) return <p>Evaluate the current proposal to inspect governance.</p>;
  const supported = governance.guardrails.filter(item => item.result === 'review' && item.overrideable);
  return <section aria-label="Policy details"><h4>Governance policy</h4><dl className="runtime-grid"><dt>Policy Version</dt><dd>{governance.policy_version_id}</dd><dt>Policy Outcome</dt><dd>{policyLabel(governance.policy_outcome)}</dd><dt>Calibrated Confidence</dt><dd>{governance.calibrated_confidence === null ? 'Unavailable' : governance.calibrated_confidence.toFixed(3)}</dd><dt>Raw Model Confidence</dt><dd>{governance.raw_confidence === null ? 'Unavailable' : `${governance.raw_confidence.toFixed(3)} (uncalibrated)`}</dd></dl><p>{governance.confidence_reason}</p>
    <div className="table-responsive"><table className="table"><thead><tr><th>Rule</th><th>Result</th><th>Reason</th></tr></thead><tbody>{governance.guardrails.map(item => <tr key={item.rule_id}><td>{item.rule_id} · v{item.rule_version}</td><td>{item.tier0_prior_approval ? 'PREVIOUSLY REVIEWED' : item.result.toUpperCase()}</td><td>{item.reason_summary}{item.override_reason && ` Override: ${item.override_reason}`}</td></tr>)}</tbody></table></div>
    {!!supported.length && <fieldset><legend className="h6">Request a supported soft-rule override</legend><label>Override rule<select aria-label="Override rule" className="form-select" value={rule} onChange={event => setRule(event.target.value)}><option value="">Select a review rule</option>{supported.map(item => <option key={item.rule_id}>{item.rule_id}</option>)}</select></label><label className="d-block my-2">Override reason<textarea className="form-control" maxLength={500} value={reason} onChange={event => setReason(event.target.value)} /></label><button className="btn btn-outline-primary" disabled={!rule || !reason.trim()} onClick={() => { override({ rule_id: rule, reason: reason.trim() }); setRule(''); setReason(''); }}>Apply rule override</button><p className="small">Save mappings records your reason and identity in the audit history. Hard rules cannot be overridden.</p></fieldset>}
  </section>;
}
