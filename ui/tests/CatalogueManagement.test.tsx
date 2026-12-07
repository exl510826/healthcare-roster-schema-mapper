import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import CatalogueManagement from '../src/CatalogueManagement';
import type { ManagedColumn } from '../src/catalogueApi';

const column: ManagedColumn = {
  canonical_id: 'test.member', canonical_name: 'TEST_MEMBER', description: 'Synthetic definition', domain: 'Member',
  data_type: 'string', active: true, is_synthetic: false, created_at: '', updated_at: '', business_definition: '',
  aliases: ['test member alias'], abbreviations: ['TMA'], negative_keywords: [], example_values: [],
  valid_lob_target_ids: [], alias_records: [
    { alias_text: 'test member alias', alias_type: 'alias', active: true },
    { alias_text: 'TMA', alias_type: 'abbreviation', active: true },
  ],
};
const lob = { lob_target_id: 'test.lob', lob_target_name: 'Test LOB', lob: 'Test', entity: null, state: null, active: true };
const version = { catalogue_version_id: 'v1', version_number: 1, snapshot_hash: 'a'.repeat(64), change_summary: 'Baseline', created_at: '2026-10-16T00:00:00' };
const respond = (value: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(value), { status }));
let records: ManagedColumn[];

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
  records = structuredClone([column]);
  vi.stubGlobal('fetch', vi.fn((input: string, options?: RequestInit) => {
    const url = new URL(input, 'http://localhost');
    if (url.pathname.endsWith('/output-schemas')) return respond([]);
    if (url.pathname.endsWith('/semantic/rebuild')) return respond({ status: 'ready' });
    if (options?.method && options.method !== 'GET') return respond({ version });
    if (url.pathname.endsWith('/catalogue/version')) return respond(version);
    if (url.pathname.endsWith('/catalogue/versions')) return respond([version]);
    if (url.pathname.endsWith('/catalogue/versions/v1')) return respond({ ...version, snapshot_json: '{"canonical_columns":[]}' });
    if (url.pathname.endsWith('/lob-targets')) return respond([lob]);
    if (url.pathname.endsWith('/canonical-columns')) return respond(records.filter(item => {
      const q = url.searchParams.get('q')?.toLowerCase() ?? '';
      return `${item.canonical_id} ${item.canonical_name} ${item.aliases}`.toLowerCase().includes(q);
    }));
    return respond({});
  }));
});

async function ready() {
  render(<CatalogueManagement />);
  await screen.findByText('TEST_MEMBER');
}

it('renders managed records and searches by ID, name and alias through SQL API parameters', async () => {
  await ready();
  expect(screen.getByRole('columnheader', { name: 'standard_target' })).toBeVisible();
  expect(screen.queryByText(/Current catalogue|Snapshot SHA-256/)).not.toBeInTheDocument();
  for (const text of ['test.member', 'TEST_MEMBER', 'test member alias']) {
    await userEvent.clear(screen.getByLabelText('Search catalogue'));
    await userEvent.type(screen.getByLabelText('Search catalogue'), text);
    await waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([url]) => new URL(String(url), 'http://localhost').searchParams.get('q') === text)).toBe(true));
    expect(await screen.findByText('TEST_MEMBER')).toBeVisible();
  }
});

it('sends domain, data type and applicability filters and keeps status cards in sync with the dropdown', async () => {
  await ready();
  await userEvent.type(screen.getByLabelText('Domain filter'), 'Member');
  await userEvent.selectOptions(screen.getByLabelText('Data type filter'), 'string');
  await userEvent.selectOptions(screen.getByLabelText('Active filter'), 'true');
  await userEvent.selectOptions(screen.getByLabelText('LOB applicability filter'), 'test.lob');
  await userEvent.selectOptions(screen.getByLabelText('Sort catalogue'), 'domain');
  await userEvent.click(screen.getByRole('button', { name: 'Ascending' }));
  await waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).includes('active=all&domain=Member&data_type=string&lob=test.lob'))).toBe(true));
  expect(screen.getByRole('button', { name: 'Active' })).toHaveAttribute('aria-pressed', 'true');
  await userEvent.click(screen.getByRole('button', { name: 'Inactive' }));
  expect(screen.getByLabelText('Active filter')).toHaveValue('false');
  expect(await screen.findByText('No standard columns match these filters.')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Descending' })).toBeVisible();
});

it('shows editable-field examples without filling the new column or target', async () => {
  const original = vi.mocked(fetch).getMockImplementation()!;
  vi.mocked(fetch).mockImplementation((url, options) => String(url).startsWith('/api/output-schemas')
    ? respond([{ output_schema_id: 'MEDICAID_V2', schema_name: 'Provider Demographics', source_lob: 'MEDICAID', version: 2, active: true }])
    : original(url, options));
  await ready();
  await userEvent.click(screen.getByRole('button', { name: 'Add Standard Column' }));
  const form = within(screen.getByRole('form', { name: 'Standard column editor' }));
  expect(form.getByPlaceholderText('medicaid.v2.provider_directory_reference')).toHaveValue('');
  expect(form.getByPlaceholderText('DirectoryReference')).toHaveValue('');
  expect(form.getByPlaceholderText('MEDICAID')).toHaveValue('');
  await userEvent.selectOptions(form.getByLabelText('Field kind'), 'vector');
  expect(form.getAllByPlaceholderText('DirectoryLanguage_*')).toHaveLength(2);
  await userEvent.type(form.getByLabelText('Vector target template'), 'InterpretationLanguage_*');
  expect(form.getByPlaceholderText('InterpretationLanguage_*')).toHaveValue('');
  expect(form.getByLabelText('Synthetic example values (one per line)')).toHaveAttribute('placeholder', 'English\nSpanish');
  await userEvent.selectOptions(form.getByLabelText('Data Type'), 'date');
  expect(form.getByLabelText('Synthetic example values (one per line)')).toHaveAttribute('placeholder', '2026-01-15\n2026-02-01');
  await userEvent.click(form.getByRole('button', { name: 'Add alias or abbreviation' }));
  await userEvent.selectOptions(form.getByLabelText('Alias type 1'), 'abbreviation');
  expect(form.getByPlaceholderText('Dir Lang')).toHaveValue('');
  expect(vi.mocked(fetch).mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(0);
});

it('creates a canonical with metadata, aliases and a new LOB target entered from scratch', async () => {
  await ready();
  await userEvent.click(screen.getByRole('button', { name: 'Add Standard Column' }));
  const dialog = screen.getByRole('dialog', { name: 'Add Standard Column' });
  const form = within(within(dialog).getByRole('form', { name: 'Standard column editor' }));
  await userEvent.type(form.getByLabelText('Standard Column ID'), 'test.new');
  await userEvent.type(form.getByLabelText('standard_target'), 'NEW');
  await userEvent.type(form.getByLabelText('Domain'), 'Coverage');
  expect(form.getByLabelText('LOB Target ID')).toHaveValue('');
  expect(form.getByLabelText('LOB Target Name')).toHaveValue('');
  expect(form.getByLabelText('LOB', { exact: true })).toHaveValue('');
  expect(form.queryByLabelText('Default LOB Target')).not.toBeInTheDocument();
  await userEvent.type(form.getByLabelText('LOB Target ID'), 'test.new.target');
  await userEvent.type(form.getByLabelText('LOB Target Name'), 'CoverageDate');
  await userEvent.type(form.getByLabelText('LOB', { exact: true }), 'Test');
  await userEvent.selectOptions(form.getByLabelText('Data Type'), 'date');
  await userEvent.type(form.getByLabelText('Business Definition'), 'A synthetic date');
  await userEvent.type(form.getByLabelText('Negative keywords (one per line)'), 'term\nend');
  await userEvent.type(form.getByLabelText('Synthetic example values (one per line)'), '2000-01-01');
  await userEvent.click(form.getByRole('button', { name: 'Add alias or abbreviation' }));
  await userEvent.type(form.getByLabelText('Alias text 1'), 'new_date');
  await userEvent.click(form.getByRole('button', { name: 'Add alias or abbreviation' }));
  await userEvent.type(form.getByLabelText('Alias text 2'), 'ND');
  await userEvent.selectOptions(form.getByLabelText('Alias type 2'), 'abbreviation');
  expect(vi.mocked(fetch).mock.calls.filter(([url]) => url === '/api/semantic/rebuild')).toHaveLength(0);
  await userEvent.click(form.getByRole('button', { name: 'Save Standard Column' }));
  await screen.findByText('Standard column saved.');
  expect(vi.mocked(fetch).mock.calls.filter(([url]) => url === '/api/semantic/rebuild')).toHaveLength(1);
  expect(dialog).not.toBeInTheDocument();
  const call = vi.mocked(fetch).mock.calls.find(([, options]) => options?.method === 'POST');
  const body = JSON.parse(String(call?.[1]?.body));
  expect(body).toMatchObject({
    canonical_id: 'test.new', data_type: 'date', description: '', negative_keywords: ['term', 'end'],
    example_values: ['2000-01-01'], valid_lob_target_ids: [],
    lob_target: { lob_target_id: 'test.new.target', lob_target_name: 'CoverageDate', lob: 'Test', active: true },
  });
  expect(body.alias_records[1].alias_type).toBe('abbreviation');
  expect(body).not.toHaveProperty('catalogue_version_id');
});

it('keeps IDs immutable, edits metadata and soft-deactivates/reactivates aliases', async () => {
  records[0].alias_records[0] = { ...records[0].alias_records[0], alias_id: 'server-owned' } as typeof records[0]['alias_records'][number];
  await ready();
  await userEvent.click(screen.getByRole('button', { name: 'Edit test.member' }));
  const form = within(screen.getByRole('form', { name: 'Standard column editor' }));
  expect(form.getByLabelText('Standard Column ID')).toHaveAttribute('readonly');
  expect(form.getByText('Default LOB Target')).toBeVisible();
  await userEvent.click(form.getByLabelText('Alias active 1'));
  await userEvent.click(form.getByLabelText('Alias active 2'));
  await userEvent.click(form.getByLabelText('Alias active 2'));
  await userEvent.type(form.getByLabelText('Description'), ' edited');
  await userEvent.click(form.getByRole('button', { name: 'Save Standard Column' }));
  await screen.findByText('Standard column saved.');
  const body = JSON.parse(String(vi.mocked(fetch).mock.calls.find(([, options]) => options?.method === 'PUT')?.[1]?.body));
  expect(body.alias_records[0]).toEqual({ alias_text: 'test member alias', alias_type: 'alias', active: false });
  expect(body.alias_records[1].active).toBe(true);
});

it('keeps the standard column dialog and entered values when a save is rejected', async () => {
  await ready();
  const original = vi.mocked(fetch).getMockImplementation()!;
  vi.mocked(fetch).mockImplementation((url, options) => options?.method === 'POST'
    ? respond({ detail: 'This ID already exists.' }, 409) : original(url, options));
  await userEvent.click(screen.getByRole('button', { name: 'Add Standard Column' }));
  const dialog = within(screen.getByRole('dialog', { name: 'Add Standard Column' }));
  await userEvent.type(dialog.getByLabelText('Standard Column ID'), 'test.member');
  await userEvent.type(dialog.getByLabelText('standard_target'), 'TEST_MEMBER');
  await userEvent.type(dialog.getByLabelText('Domain'), 'Member');
  await userEvent.type(dialog.getByLabelText('LOB Target ID'), 'test.new.target');
  await userEvent.type(dialog.getByLabelText('LOB Target Name'), 'Member');
  await userEvent.type(dialog.getByLabelText('LOB', { exact: true }), 'Test');
  await userEvent.click(dialog.getByRole('button', { name: 'Save Standard Column' }));
  expect(await dialog.findByRole('alert')).toHaveTextContent('This ID already exists.');
  expect(vi.mocked(fetch).mock.calls.filter(([url]) => url === '/api/semantic/rebuild')).toHaveLength(0);
  expect(dialog.getByLabelText('Standard Column ID')).toHaveValue('test.member');
  expect(dialog.getByLabelText('LOB Target ID')).toHaveValue('test.new.target');
  await userEvent.click(dialog.getByRole('button', { name: 'Cancel' }));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

it('supports canonical activation controls', async () => {
  await ready();
  await userEvent.click(screen.getByRole('button', { name: 'Deactivate test.member' }));
  await screen.findByText('Standard column activation updated.');
  expect(vi.mocked(fetch).mock.calls.some(([url, options]) => String(url).endsWith('test.member/deactivate') && options?.method === 'POST')).toBe(true);
  records[0].active = false;
  await userEvent.type(screen.getByLabelText('Search catalogue'), 'test');
  await userEvent.click(await screen.findByRole('button', { name: 'Reactivate test.member' }));
  await waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).endsWith('test.member/activate'))).toBe(true));
});

it('creates and edits LOB targets with immutable ID', async () => {
  await ready();
  await userEvent.click(screen.getByRole('button', { name: 'LOB targets' }));
  const add = screen.getByRole('button', { name: 'Add LOB Target' });
  await userEvent.click(add);
  const addDialog = screen.getByRole('dialog', { name: 'Add LOB Target' });
  const form = within(addDialog);
  const id = form.getByLabelText('LOB Target ID');
  expect(id).toHaveFocus();
  expect(id).toHaveAttribute('placeholder', 'example.directory_reference');
  await userEvent.type(id, 'test.newlob');
  await userEvent.type(form.getByLabelText('LOB Target Name'), 'New target');
  await userEvent.type(form.getByLabelText('LOB', { exact: true }), 'Demographics');
  await userEvent.click(form.getByRole('button', { name: 'Save LOB target' }));
  await screen.findByText(/Configuration saved/);
  expect(addDialog).not.toBeInTheDocument();
  expect(vi.mocked(fetch).mock.calls.some(([url, options]) => String(url) === '/api/lob-targets' && options?.method === 'POST')).toBe(true);
  await userEvent.click(await screen.findByRole('button', { name: 'Edit test.lob' }));
  const editDialog = screen.getByRole('dialog', { name: 'Edit LOB Target' });
  const editor = within(editDialog);
  expect(editor.getByLabelText('LOB Target ID')).toHaveAttribute('readonly');
  expect(editor.getByLabelText('LOB Target Name')).toHaveFocus();
  await userEvent.type(editor.getByLabelText('Entity'), 'Test entity');
  const original = vi.mocked(fetch).getMockImplementation()!;
  vi.mocked(fetch).mockImplementation((url, options) => options?.method === 'PUT'
    ? respond({ detail: 'This LOB target name already exists.' }, 409) : original(url, options));
  await userEvent.click(editor.getByRole('button', { name: 'Save LOB target' }));
  expect(await editor.findByRole('alert')).toHaveTextContent('This LOB target name already exists.');
  expect(editor.getByLabelText('Entity')).toHaveValue('Test entity');
  vi.mocked(fetch).mockImplementation(original);
  await userEvent.click(editor.getByRole('button', { name: 'Save LOB target' }));
  await screen.findByText(/Configuration saved/);
  expect(editDialog).not.toBeInTheDocument();
  expect(vi.mocked(fetch).mock.calls.some(([url, options]) => String(url).endsWith('lob-targets/test.lob') && options?.method === 'PUT')).toBe(true);
});

it('shows immutable version history and snapshot detail', async () => {
  await ready();
  await userEvent.click(screen.getByRole('button', { name: 'Version history' }));
  expect(screen.getByText('Baseline')).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Version 1' }));
  expect(await screen.findByRole('heading', { name: 'Version 1 snapshot' })).toBeVisible();
});

it('shows row-level import validation and succeeds on retry', async () => {
  await ready();
  const importer = screen.getByRole('region', { name: 'Catalogue import' });
  const output = screen.getByRole('region', { name: 'Output format' });
  const catalogue = screen.getByRole('region', { name: 'Standard column catalogue' });
  expect(catalogue.compareDocumentPosition(importer) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(importer.compareDocumentPosition(output) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  const original = vi.mocked(fetch).getMockImplementation()!;
  vi.mocked(fetch).mockImplementation((url, options) => options?.method === 'POST' && String(url).includes('catalogue/import')
    ? respond({ detail: [{ row: 2, field: 'data_type', message: 'Unsupported data type.' }] }, 422) : original(url, options));
  const file = new File(['[]'], 'test.json', { type: 'application/json' });
  await userEvent.upload(screen.getByLabelText('Catalogue file'), file);
  fireEvent.submit(screen.getByRole('region', { name: 'Catalogue import' }).querySelector('form')!);
  expect(await within(importer).findByRole('alert')).toHaveTextContent('Row 2 data_type: Unsupported data type.');
  vi.mocked(fetch).mockImplementation(original);
  await userEvent.upload(screen.getByLabelText('Catalogue file'), new File([''], 'test.csv', { type: 'text/csv' }));
  fireEvent.submit(screen.getByRole('region', { name: 'Catalogue import' }).querySelector('form')!);
  expect(await screen.findByText('Catalogue import saved.')).toBeVisible();
  expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).includes('catalogue/import?format=csv'))).toBe(true);
});

it('offers a sample in Import catalogue and keeps CSV downloads with each list', async () => {
  await ready();
  const importer = within(screen.getByRole('region', { name: 'Catalogue import' }));
  expect(importer.getByRole('link', { name: 'Download sample' })).toHaveAttribute('href', '/catalogue-sample.json');
  expect(importer.queryByText('Import format')).not.toBeInTheDocument();
  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:test');
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  for (const kind of ['canonical', 'lob']) {
    if (kind === 'lob') await userEvent.click(screen.getByRole('button', { name: 'LOB targets' }));
    const actions = within(screen.getByRole('group', { name: kind === 'lob' ? 'LOB target actions' : 'Standard column actions' }));
    fireEvent.click(actions.getByRole('button', { name: 'Download CSV' }));
    await waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).includes(`format=csv&kind=${kind}`))).toBe(true));
    await screen.findByText('CSV downloaded, including inactive entries.');
  }
});
