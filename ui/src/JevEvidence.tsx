import type { BulkRow } from './sheetWorkflowApi';

const percent = (value: unknown) => typeof value === 'number' ? `${(value * 100).toFixed(1)}%` : 'unavailable';
export default function JevEvidence({ row }: { row: BulkRow }) {
  const provenance = row.provenance_json || {};
  const prior = (provenance.original_advice || provenance) as Record<string, unknown>;
  const result = row.recommendation;
  const jev = result?.jev;
  const reason = result?.escalation_reason || prior.escalation_reason;
  if (!reason) return null;
  const status = jev?.status || prior.jev_status;
  const http = jev?.http_status || prior.jev_http_status;
  const httpReasons: Record<number, string> = {
    401: 'JEV rejected access. Check the backend API key.',
    402: 'JEV reported an account credit/payment problem.',
    422: 'JEV rejected the request format or input limits.',
    429: 'JEV rate limit was reached.',
    502: 'JEV reported an upstream service failure.',
    503: 'JEV service was unavailable.',
  };
  const choice = jev?.raw_choice || prior.jev_choice;
  const probability = jev?.probability ?? prior.jev_probability;
  const runnerUp = jev?.runner_up_probability ?? prior.jev_runner_up_probability;
  const descriptions: Record<string, string> = {
    disabled: 'JEV was disabled or local-only mode was enabled.',
    unavailable: 'JEV did not return a usable response.', timeout: 'JEV timed out.',
    invalid: 'The JEV response failed validation.', needs_review: 'JEV chose NEEDS_REVIEW.',
    low_probability: 'JEV choice probability was below the routing threshold.',
    low_margin: 'JEV choices were too close to separate safely.',
    context_limit: 'The request exceeded the JEV input limit.',
  };
  return <details className="jev-evidence"><summary>Why Qwen was used</summary>
    <p>{typeof http === 'number' && httpReasons[http] || descriptions[String(reason)] || `Escalation: ${String(reason)}`}{http ? ` HTTP ${http}.` : ''}</p>
    {status === 'ok' && <><p>JEV choice: {String(choice || 'unavailable')} · probability {percent(probability)} · runner-up {percent(runnerUp)}.</p>
      <p>Required probability: {percent(prior.routing_threshold)}. Required lead over runner-up: {percent(prior.routing_margin)}. Actual lead: {percent(typeof probability === 'number' && typeof runnerUp === 'number' ? probability - runnerUp : null)}.</p>
      {(jev?.confidence ?? prior.jev_confidence) != null && <p>Provider confidence: {percent(jev?.confidence ?? prior.jev_confidence)}.</p>}</>}
    <p className="small">These are response facts and routing rules. JEV supplies no written explanation. Scores are not a guarantee of correctness.</p>
  </details>;
}
