import { useEffect, useRef, useState } from 'react';
import { recentAutoApprovals } from './sheetWorkflowApi';
import type { AutoApprovalNotice } from './sheetWorkflowApi';
import { workspaceLink } from './workspaceRoutes';

const storageKey = 'agent-mapper:dismissed-tier0-approvals';
const sessionKey = 'agent-mapper:tier0-notifications-since';

function loadSessionStart(): number {
  const now = Date.now();
  try {
    const saved = Number(sessionStorage.getItem(sessionKey));
    if (Number.isFinite(saved) && saved > 0 && saved <= now) return saved;
    sessionStorage.setItem(sessionKey, String(now));
  } catch { /* Notifications still work for the current page load. */ }
  return now;
}

function loadDismissed(): Set<string> {
  try {
    const stored: unknown = JSON.parse(sessionStorage.getItem(storageKey) ?? '[]');
    if (Array.isArray(stored)) return new Set(stored.filter(id => typeof id === 'string'));
  } catch { /* The queue still works when browser storage is unavailable. */ }
  return new Set();
}

export default function AutoApprovalNotifications() {
  const [pending, setPending] = useState<AutoApprovalNotice[]>([]);
  const [since] = useState(loadSessionStart);
  const [initialDismissed] = useState(loadDismissed);
  const dismissed = useRef(initialDismissed);
  const notice = pending[0];
  const mappingUrl = notice && `${workspaceLink('mapping', notice.file_id, notice.sheet_id, notice.extraction_revision)}&run=${notice.run_id}`;

  useEffect(() => {
    const controller = new AbortController();
    let fetching = false;
    async function refresh() {
      if (fetching || controller.signal.aborted || document.visibilityState === 'hidden') return;
      fetching = true;
      try {
        const recent = await recentAutoApprovals(controller.signal);
        if (controller.signal.aborted || !Array.isArray(recent)) return;
        setPending(previous => {
          const queued = new Set(previous.map(item => item.run_id));
          const fresh = recent.filter(item => Date.parse(item.approved_at) >= since
            && !dismissed.current.has(item.run_id) && !queued.has(item.run_id));
          return fresh.length ? [...fresh, ...previous] : previous;
        });
      } catch { /* An unavailable backend is already reported by the connection indicator. */ }
      finally { fetching = false; }
    }
    void refresh();
    const timer = window.setInterval(refresh, 3000);
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [since]);

  function dismiss(runId: string) {
    dismissed.current.add(runId);
    try { sessionStorage.setItem(storageKey, JSON.stringify([...dismissed.current].slice(-200))); }
    catch { /* Preserve dismissal in this open app even without browser storage. */ }
    setPending(previous => previous.filter(item => item.run_id !== runId));
  }

  return <section className="tier0-notifications" aria-label="Mapping notifications">
    <div className="visually-hidden" aria-live="polite" aria-atomic="true">
      {notice ? `${notice.filename}, ${notice.sheet_name}: auto-approved because all columns reused Tier 0 decisions.` : ''}
    </div>
    {notice && mappingUrl && <div className="toast show">
      <div className="toast-header text-bg-success">
        <strong className="me-auto">Auto-approved (Tier 0)</strong>
        <button type="button" className="btn-close btn-close-white" aria-label="Dismiss approval notification" onClick={() => dismiss(notice.run_id)} />
      </div>
      <div className="toast-body">
        <strong>{notice.filename}</strong>
        <p className="mb-2">{notice.sheet_name}: every column reused a previously approved Tier 0 decision.</p>
        <div className="d-flex flex-wrap align-items-center gap-2">
          <a className="btn btn-sm btn-outline-success" href={mappingUrl} onClick={() => dismiss(notice.run_id)}>View approved mapping</a>
          <a className="btn btn-sm btn-success" href={`${mappingUrl}&edit=1`} onClick={() => dismiss(notice.run_id)}>Edit Mapping</a>
          {pending.length > 1 && <span className="small">{pending.length - 1} more</span>}
        </div>
      </div>
    </div>}
  </section>;
}
