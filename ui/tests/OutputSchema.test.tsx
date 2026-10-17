import { render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import OutputSchemaSettings from '../src/OutputSchemaSettings';
import { listOutputSchemas } from '../src/outputSchemaApi';

afterEach(() => vi.unstubAllGlobals());

it('shows source context, final output names and canonical transformation metadata separately', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ source_lob: 'MEDICAID', version: 1, columns: [{ output_column_id: 'medicaid.v1.NPI', output_column_name: 'NPI', standardized_col_name: 'PROVIDER_NPI', domain: 'Provider Identifier', data_type: 'string', transformation_rule: 'Preserve leading zeros' }] }))));
  render(<OutputSchemaSettings />);
  expect(await screen.findByText('PROVIDER_NPI')).toBeVisible();
  expect(screen.getByRole('cell', { name: 'NPI' })).toBeVisible();
  expect(screen.getByText('Preserve leading zeros')).toBeVisible();
  expect(screen.getByText('MEDICAID', { exact: true })).toBeVisible();
});

it('shows a recoverable output-schema error', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 503 })));
  render(<OutputSchemaSettings />);
  expect(await screen.findByRole('alert')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Retry schema' })).toBeEnabled();
});

it('rejects a failed schema lookup instead of inventing output choices', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 503 })));
  await expect(listOutputSchemas()).rejects.toThrow('Cannot load output schemas');
});
