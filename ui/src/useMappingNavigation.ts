import { useCallback, useEffect, useRef, useState } from 'react';

function readRoute() {
  const [page = 'workspace', query = ''] = window.location.hash.slice(1).split('?');
  const params = new URLSearchParams(query);
  return { page: ['workspace', 'canonical', 'history', 'header-history', 'settings'].includes(page) ? page : 'workspace',
    file: params.get('file') ?? '', view: params.get('view') ?? '',
    sheet: params.get('sheet') ?? '', run: params.get('run') ?? '', revision: Number(params.get('revision') || 0) };
}

export default function useMappingNavigation() {
  const [route, setRoute] = useState(readRoute);
  const dirty = useRef(false);
  const acceptedUrl = useRef(window.location.href);
  const onDirtyChange = useCallback((next: boolean) => {
    dirty.current = next;
    if (next) acceptedUrl.current = window.location.href;
  }, []);
  useEffect(() => {
    const confirm = () => !dirty.current || window.confirm('Discard unsaved edits and leave this workspace?');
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
      if (dirty.current) { event.preventDefault(); event.returnValue = ''; }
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
  return { route, onDirtyChange };
}
