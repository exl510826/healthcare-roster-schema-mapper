import { useCallback, useEffect, useRef, useState } from 'react';

function readRoute(hash = window.location.hash) {
  const [segment = 'workspace', query = ''] = hash.slice(1).split('?');
  const params = new URLSearchParams(query);
  const file = params.get('file') ?? '';
  const view = params.get('view') ?? '';
  // Older links put the file editor under Workspace or History.
  const page = file ? (view === 'mapping' ? 'mapping' : 'headers')
    : ['workspace', 'file-lifecycle', 'headers', 'mapping', 'canonical', 'history', 'header-history', 'settings', 'system'].includes(segment) ? segment : 'workspace';
  return { page, file, view,
    sheet: params.get('sheet') ?? '', run: params.get('run') ?? '', revision: Number(params.get('revision') || 0) };
}

export default function useMappingNavigation() {
  const navigation = window.performance.getEntriesByType?.('navigation')[0] as PerformanceNavigationTiming | undefined;
  const resetOnReload = useRef(navigation?.type === 'reload');
  const [route, setRoute] = useState(() => readRoute(resetOnReload.current ? '#workspace' : window.location.hash));
  const dirty = useRef(false);
  const navigationLocked = useRef(false);
  const acceptedUrl = useRef(window.location.href);
  const onDirtyChange = useCallback((next: boolean) => {
    dirty.current = next;
    if (next) acceptedUrl.current = window.location.href;
  }, []);
  const onNavigationLock = useCallback((locked: boolean) => {
    if (locked && !navigationLocked.current) acceptedUrl.current = window.location.href;
    navigationLocked.current = locked;
  }, []);
  useEffect(() => {
    if (resetOnReload.current) {
      window.history.replaceState(window.history.state, '', '#workspace');
      acceptedUrl.current = window.location.href;
      resetOnReload.current = false;
    }
    const confirm = () => !navigationLocked.current && (!dirty.current || window.confirm('Discard unsaved edits and leave this workspace?'));
    const click = (event: MouseEvent) => {
      const anchor = event.target instanceof Element ? event.target.closest('a') : null;
      if (!anchor || anchor.hasAttribute('download') || anchor.target === '_blank'
          || anchor.hash === '#main-content' || anchor.href === window.location.href) return;
      if (!confirm()) { event.preventDefault(); event.stopImmediatePropagation(); }
      else dirty.current = false;
    };
    const changed = () => {
      if (window.location.href !== acceptedUrl.current && !confirm()) {
        window.history.replaceState(null, '', acceptedUrl.current);
        return;
      }
      dirty.current = false;
      acceptedUrl.current = window.location.href;
      setRoute(readRoute());
    };
    const unload = (event: BeforeUnloadEvent) => {
      if (dirty.current || navigationLocked.current) { event.preventDefault(); event.returnValue = ''; }
    };
    document.addEventListener('click', click, true);
    window.addEventListener('hashchange', changed);
    window.addEventListener('beforeunload', unload);
    return () => {
      document.removeEventListener('click', click, true);
      window.removeEventListener('hashchange', changed);
      window.removeEventListener('beforeunload', unload);
    };
  }, []);
  return { route, onDirtyChange, onNavigationLock };
}
