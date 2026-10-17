import { useEffect, useState } from 'react';
import { catalogueRequest } from './catalogueApi';

type Settings = { local_only?: boolean; jev_enabled: boolean; jev_key_configured: boolean; jev_model: string; threshold: number; margin: number; model: string; prompt_version: string };
export default function ReasoningSettings() {
  const [data, setData] = useState<Settings | null>(null); const [error, setError] = useState('');
  useEffect(() => { const controller = new AbortController(); catalogueRequest<Settings>('reasoning/status', { signal: controller.signal }).then(setData).catch(error => { if (!controller.signal.aborted) setError(error.message); }); return () => controller.abort(); }, []);
  return <section className="note-card mb-4" aria-label="AI recommendation settings"><h2>AI recommendations</h2><p>JEV makes a bounded choice first. Ambiguous or unavailable results use local Qwen. Every recommendation requires human review.</p>
    {error && <p role="alert">{error}</p>}{data && <dl className="runtime-grid"><dt>Local-only mode</dt><dd>{data.local_only ? 'Enabled; hosted calls disabled' : 'Disabled; hosted JEV may be requested'}</dd><dt>JEV</dt><dd>{data.jev_enabled && data.jev_key_configured ? 'Configured' : 'Unavailable / disabled; local fallback'}</dd><dt>JEV model</dt><dd>{data.jev_model}</dd><dt>Escalation probability / margin</dt><dd>{data.threshold} / {data.margin}</dd><dt>Local reasoning model</dt><dd>{data.model}</dd><dt>Prompt</dt><dd>{data.prompt_version}</dd></dl>}
    <p className="small mt-3">Checks here make no paid JEV calls. AI requests run one column at a time. Probability and model confidence are uncalibrated evidence.</p>
  </section>;
}
