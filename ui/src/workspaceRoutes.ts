export function workspaceLink(view = '', file = '', sheet = '', revision?: number, row?: number | null, output?: string) {
  const query = new URLSearchParams();
  if (view) query.set('view', view);
  if (file) query.set('file', file);
  if (sheet) query.set('sheet', sheet);
  if (revision !== undefined) query.set('revision', String(revision));
  if (row !== undefined && row !== null) query.set('row', String(row));
  if (output !== undefined) query.set('output', output);
  return `#${view === 'headers' ? 'header-history' : view === 'mapping' ? 'history' : 'workspace'}${query.size ? `?${query}` : ''}`;
}

export function extractionQuery(revision?: number) {
  return revision === undefined ? '' : `?expected_revision=${revision}`;
}

export function extractionUrl(url: string) {
  const params = new URLSearchParams(window.location.hash.split('?')[1] || '');
  const revision = Number(params.get('revision'));
  const file = params.get('file'); const sheet = params.get('sheet');
  if (params.get('view') !== 'mapping' || !Number.isInteger(revision) || revision < 1 || !file || !sheet
    || !url.includes(`files/${encodeURIComponent(file)}/sheets/${encodeURIComponent(sheet)}/`)) return url;
  return `${url}${url.includes('?') ? '&' : '?'}expected_revision=${revision}`;
}
