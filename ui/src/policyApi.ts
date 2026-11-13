import { extractionUrl } from './workspaceRoutes';
import type { DecisionInput } from './mappingApi';

export type RuleOverride = { rule_id: string; reason: string };
export type Guardrail = { rule_id: string; rule_version: string; result: 'pass' | 'review' | 'block'; reason_summary: string; override_reason?: string; overrideable?: boolean; tier0_prior_approval?: string };
export type Governance = { source_header_id: string; policy_version_id: string; policy_outcome: 'eligible' | 'needs_review' | 'blocked'; calibrated_confidence: number | null; raw_confidence: number | null; confidence_reason: string; guardrails: Guardrail[] };
export const policyLabel = (value: string) => ({ eligible: 'Eligible', needs_review: 'Needs Review', blocked: 'Blocked' }[value] ?? value);

export async function evaluatePolicy(file: string, sheet: string, decisions: DecisionInput[], signal?: AbortSignal): Promise<Governance[]> {
  const response = await fetch(extractionUrl(`/api/files/${encodeURIComponent(file)}/sheets/${encodeURIComponent(sheet)}/mapping/evaluate-policy`), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ decisions }), signal });
  const payload = await response.json();
  if (!response.ok) throw new Error(typeof payload.detail === 'string' ? payload.detail : 'Policy evaluation failed. Check selections and retry.');
  return payload.evaluations;
}
