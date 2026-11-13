import OutputSchemaSettings from './OutputSchemaSettings';
import { useEffect } from 'react';
import type { Health, LobTarget } from './api';
import { useApi } from './useApi';
import MappingWorkspace from './MappingWorkspace';
import HeaderDetection from './HeaderDetection';
import HeaderDetectionHistory from './HeaderDetectionHistory';
import ManualMappingPage from './ManualMappingPage';
import CatalogueManagement from './CatalogueManagement';
import SheetMappingHistory from './SheetMappingHistory';
import MemoryRegistry from './MemoryRegistry';
import SemanticSettings from './SemanticSettings';
import ReasoningSettings from './ReasoningSettings';
import PolicySettings from './PolicySettings';
import useMappingNavigation from './useMappingNavigation';
import AutoApprovalNotifications from './AutoApprovalNotifications';

const pages = [
  { id: 'workspace', name: 'Mapping Workspace', icon: '▦' },
  { id: 'header-history', name: 'Header Detection History', icon: '◷' },
  { id: 'history', name: 'Mapping History', icon: '◷' },
  { id: 'canonical', name: 'Canonical Columns', icon: '≡' },
  { id: 'settings', name: 'Settings', icon: '⚙' },
] as const;
function ErrorState({ message, retry }: { message: string; retry: () => void }) {
  return <div role="alert" className="alert alert-danger d-flex align-items-center justify-content-between gap-3">
    <span>{message}</span><button className="btn btn-outline-danger btn-sm flex-shrink-0" onClick={retry}>Try again</button>
  </div>;
}

function DatabaseStatus() {
  const { result, retry } = useApi<Health>('health');
  return <div className="connection-box">
    <span className={`status-dot ${result.state === 'success' && result.data.database === 'connected' ? 'online' : ''}`} />
    <span>{result.state === 'loading' ? 'Checking connection…' : result.state === 'success' && result.data.database === 'connected' ? 'Database connected' : 'Connection unavailable'}</span>
    {result.state === 'error' && <button className="connection-retry" onClick={retry}>Retry</button>}
  </div>;
}

function Settings() {
  const { result, retry } = useApi<LobTarget[]>('lob-targets');
  return <>
    <div className="eyebrow">LOCAL ENVIRONMENT</div><h1>Settings</h1>
    <p className="page-intro">A simple foundation, connected to your local database.</p>
    <section className="note-card mb-4"><h2>Runtime overview</h2>
      <dl className="runtime-grid"><dt>Application</dt><dd>Agent-Mapper · Phase 10</dd><dt>Storage</dt><dd>Microsoft SQL Server · Windows Authentication</dd><dt>Mapping provider</dt><dd>Deterministic memory · human review</dd><dt>External model APIs</dt><dd>JEV bounded decisions; local Qwen fallback</dd></dl>
    </section>
    <OutputSchemaSettings />
    <MemoryRegistry />
    <SemanticSettings />
    <ReasoningSettings />
    <PolicySettings />
    <section className="note-card"><h2>LOB targets</h2><p>Manage LOB targets from Canonical Columns → LOB targets.</p>
      {result.state === 'loading' && <p role="status">Loading LOB targets…</p>}
      {result.state === 'error' && <ErrorState message={result.message} retry={retry} />}
      {result.state === 'success' && (result.data.length === 0 ? <p>No LOB targets yet. Run the synthetic seed command.</p> : <ul className="list-group list-group-flush">{result.data.map(target => <li className="list-group-item px-0" key={target.lob_target_id}><strong>{target.lob_target_name}</strong> <span className="source-label ms-2">{target.is_synthetic ? 'Synthetic' : 'Catalogue'}</span><div className="small text-secondary mt-2">LOB: {target.lob} · Entity: {target.entity ?? 'Unspecified'} · State: {target.state ?? 'Unspecified'}</div></li>)}</ul>)}
    </section>
  </>;
}

export default function App() {
  const { route, onDirtyChange } = useMappingNavigation();
  const page = route.page;
  const viewName = route.file ? route.view === 'mapping' ? 'Manual Mapping' : 'Header Detection' : pages.find(item => item.id === page)?.name;
  useEffect(() => { document.title = `${viewName} | Agent-Mapper`; document.getElementById('main-content')?.focus(); }, [viewName, route.file, route.sheet]);
  return <div className="app-layout">
    <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus(); }}>Skip to content</a>
    <aside className="sidebar">
      <a className="brand" href="#workspace"><span className="brand-mark" aria-hidden="true">A</span><span>Agent-Mapper<small>ROSTER INTELLIGENCE</small></span></a>
      <div className="nav-label">WORKSPACE</div>
      <nav aria-label="Main navigation" className="nav flex-column">{pages.map(item => <a key={item.id} href={`#${item.id}`} className={`nav-link ${page === item.id ? 'active' : ''}`} aria-current={page === item.id ? 'page' : undefined}><span className="nav-icon" aria-hidden="true">{item.icon}</span>{item.name}</a>)}</nav>
      <div className="sidebar-footer"><div className="local-label">LOCAL DEVELOPMENT</div><DatabaseStatus /><div className="version-label">Phase 10 · Provider demographics</div></div>
    </aside>
    <div className="main-shell"><header className="topbar"><span>Agent-Mapper <span className="breadcrumb-separator">/</span> <strong>{viewName}</strong></span><span className="environment-pill"><span className="status-dot online" />Local workspace</span></header>
      <main id="main-content" tabIndex={-1}>
        {route.file && (route.view === 'mapping'
          ? <ManualMappingPage key={`${route.file}-${route.sheet}-${route.revision}`} fileId={route.file} sheetId={route.sheet} revision={route.revision} runId={route.run} onDirtyChange={onDirtyChange} />
          : <HeaderDetection key={`${route.file}-${route.sheet}`} fileId={route.file} initialSheet={route.sheet} onDirtyChange={onDirtyChange} />)}
        {!route.file && page === 'workspace' && <MappingWorkspace />}
        {!route.file && page === 'canonical' && <CatalogueManagement />}
        {!route.file && page === 'settings' && <Settings />}
        {!route.file && page === 'history' && <SheetMappingHistory />}
        {!route.file && page === 'header-history' && <HeaderDetectionHistory />}
        <footer className="content-footer"><span>Built for clarity. Designed for human review.</span><span>PHASE 10 / 10</span></footer>
      </main>
    </div>
    <AutoApprovalNotifications />
  </div>;
}
