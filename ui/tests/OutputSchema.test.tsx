import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import OutputVersionManager from '../src/OutputVersionManager';
import { listOutputSchemas } from '../src/outputSchemaApi';

afterEach(() => vi.unstubAllGlobals());

it('shows the active version and offers explicit activation of existing versions', async () => {
  const onActivated = vi.fn();
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}')));
  const schemas = [1, 2].map(version => ({
    output_schema_id: `medicaid-v${version}`, source_lob: 'MEDICAID', schema_name: `Provider V${version}`,
    version, active: version === 2,
  }));
  render(<OutputVersionManager schemas={schemas} busy={false} onActivated={onActivated}
    perform={async action => { await action(); return true; }} />);
  expect(screen.getByText('V2 · MEDICAID · Provider V2 · Active')).not.toBeVisible();
  await userEvent.click(screen.getByText('Manage output versions'));
  expect(screen.getByText('V2 · MEDICAID · Provider V2 · Active')).toBeVisible();
  expect(screen.getByText('V1 · MEDICAID · Provider V1 · Inactive')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Upload new version' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Make MEDICAID V1 active' }));
  expect(fetch).toHaveBeenCalledWith('/api/output-schemas/medicaid-v1/activate', { method: 'POST' });
  expect(onActivated).toHaveBeenCalledWith('medicaid-v1');
});

it('rejects a failed schema lookup instead of inventing output choices', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 503 })));
  await expect(listOutputSchemas()).rejects.toThrow('database is unavailable');
});
