import { useEffect } from 'react';
import type { Health, LobTarget } from './api';
import { useApi } from './useApi';
import ProcessFile from './ProcessFile';
import FileLifecycle from './FileLifecycle';
import HeaderDetection from './HeaderDetection';
import HeaderDetectionHistory from './HeaderDetectionHistory';
import SheetWorkList from './SheetWorkList';
import ManualMappingPage from './ManualMappingPage';
import CatalogueManagement from './CatalogueManagement';
import SheetMappingHistory from './SheetMappingHistory';
import MemoryRegistry from './MemoryRegistry';
import SemanticSettings from './SemanticSettings';
import ReasoningSettings from './ReasoningSettings';
import PolicySettings from './PolicySettings';
import useMappingNavigation from './useMappingNavigation';
import AutoApprovalNotifications from './AutoApprovalNotifications';

const appName = 'Mapper Agent';
const reviewTitle = 'Tier 3 Review';
const historyIconProps = { width: 20, height: 20, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.6, strokeLinecap: 'round', strokeLinejoin: 'round' } as const;

const navigation = [
  { label: 'Workspace', links: [
    { id: 'workspace', name: 'Process a File', icon: '▦' },
    { id: 'headers', name: 'Review Headers', icon: '≡' },
    { id: 'mapping', name: 'Map Columns', icon: '⇄' },
  ] },
  { label: 'Observability', links: [
    { id: 'file-lifecycle', name: 'File Lifecycle', icon: '◷' },
  ] },
  { label: 'History', links: [
    { id: 'header-history', name: 'Header History', icon: <svg {...historyIconProps}><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 9h18M9 9v10m6-10v10" /></svg> },
    { id: 'history', name: 'Past Mappings', icon: <svg {...historyIconProps}><path d="M15 10V7l-3-3H3v16h12v-3M7 9h4m-4 4h3m-3 4h4m2-4h8m-3-3 3 3-3 3" /></svg> },
  ] },
  { label: 'Admin', links: [
    { id: 'canonical', name: 'Standard Columns', icon: '≡' },
    { id: 'settings', name: reviewTitle, icon: '✓' },
    { id: 'system', name: 'System Information', icon: 'ⓘ' },
  ] },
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

function SystemInformation() {
  const { result, retry } = useApi<LobTarget[]>('lob-targets');
  return <>
    <h1>System Information</h1>
    <p className="page-intro">Check which services are running and manage mapping diagnostics.</p>
    <section className="note-card mb-4"><h2>Runtime overview</h2>
      <dl className="runtime-grid"><dt>Application</dt><dd>{appName} · Phase 10</dd><dt>Storage</dt><dd>Microsoft SQL Server · Windows Authentication</dd><dt>Mapping provider</dt><dd>Deterministic memory · human review</dd><dt>External model APIs</dt><dd>JEV bounded decisions; local Qwen fallback</dd></dl>
    </section>
    <SemanticSettings />
    <ReasoningSettings />
    <PolicySettings />
    <section className="note-card"><h2>LOB targets</h2><p>Manage LOB targets from Standard Columns → LOB targets.</p>
      {result.state === 'loading' && <p role="status">Loading LOB targets…</p>}
      {result.state === 'error' && <ErrorState message={result.message} retry={retry} />}
      {result.state === 'success' && (result.data.length === 0 ? <p>No LOB targets yet. Run the synthetic seed command.</p> : <ul className="list-group list-group-flush">{result.data.map(target => <li className="list-group-item px-0" key={target.lob_target_id}><strong>{target.lob_target_name}</strong> <span className="source-label ms-2">{target.is_synthetic ? 'Synthetic' : 'Catalogue'}</span><div className="small text-secondary mt-2">LOB: {target.lob} · Entity: {target.entity ?? 'Unspecified'} · State: {target.state ?? 'Unspecified'}</div></li>)}</ul>)}
    </section>
  </>;
}

export default function App() {
  const { route, onDirtyChange } = useMappingNavigation();
  const page = route.page;
  const viewName = navigation.flatMap(group => [...group.links]).find(item => item.id === page)?.name;
  useEffect(() => { document.title = `${viewName} | ${appName}`; document.getElementById('main-content')?.focus(); }, [viewName, route.file, route.sheet]);
  return <div className="app-layout">
    <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus(); }}>Skip to content</a>
    <aside className="sidebar">
      <a className="brand" href="#workspace"><span className="brand-mark" aria-hidden="true">M</span><span>{appName}<small>ROSTER INTELLIGENCE</small></span></a>
      <nav aria-label="Main navigation" className="sidebar-nav">{navigation.map(group => <div className="nav-group" role="group" aria-labelledby={`nav-${group.label}`} key={group.label}>
        <div className="nav-label" id={`nav-${group.label}`}>{group.label}</div>
        <ul className="nav">{group.links.map(item => <li key={item.id}><a href={`#${item.id}`} className={`nav-link ${page === item.id ? 'active' : ''}`} aria-current={page === item.id ? 'page' : undefined}><span className="nav-icon" aria-hidden="true">{item.icon}</span>{item.name}</a></li>)}</ul>
      </div>)}</nav>
      <div className="sidebar-footer"><div className="local-label">LOCAL DEVELOPMENT</div><DatabaseStatus /><div className="version-label">Phase 10 · Provider demographics</div></div>
    </aside>
    <div className="main-shell"><header className="topbar"><span>{appName} <span className="breadcrumb-separator">/</span> <strong>{viewName}</strong></span><span className="environment-pill"><span className="status-dot online" />Local workspace</span></header>
      <main id="main-content" tabIndex={-1}>
        {route.file && (page === 'mapping'
          ? <ManualMappingPage key={`${route.file}-${route.sheet}-${route.revision}`} fileId={route.file} sheetId={route.sheet} revision={route.revision} runId={route.run} onDirtyChange={onDirtyChange} />
          : <HeaderDetection key={`${route.file}-${route.sheet}`} fileId={route.file} initialSheet={route.sheet} onDirtyChange={onDirtyChange} />)}
        {!route.file && page === 'workspace' && <ProcessFile />}
        {!route.file && page === 'file-lifecycle' && <FileLifecycle />}
        {!route.file && page === 'headers' && <SheetWorkList key="headers" mode="headers" />}
        {!route.file && page === 'mapping' && <SheetWorkList key="mapping" mode="mapping" />}
        {!route.file && page === 'canonical' && <CatalogueManagement />}
        {!route.file && page === 'settings' && <><h1>{reviewTitle}</h1><MemoryRegistry /></>}
        {!route.file && page === 'system' && <SystemInformation />}
        {!route.file && page === 'history' && <SheetMappingHistory />}
        {!route.file && page === 'header-history' && <HeaderDetectionHistory />}
        <footer className="content-footer"><span>Built for clarity. Designed for human review.</span><span>PHASE 10 / 10</span></footer>
      </main>
    </div>
    <AutoApprovalNotifications />
  </div>;
}
