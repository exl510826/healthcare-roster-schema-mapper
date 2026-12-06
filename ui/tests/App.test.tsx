import { act, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App';

const column = {
  canonical_id: 'synthetic.member_id', canonical_name: 'MEMBER_ID',
  description: 'Synthetic member identifier.', domain: 'Demographics', data_type: 'string',
  active: true, is_synthetic: true, created_at: '', updated_at: '',
};
const respond = (data: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(data), { status }));

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn((url: string) => url.endsWith('health')
    ? respond({ status: 'ok', database: 'connected' })
    : String(url).includes('sheet-cards') ? respond({ cards: [], has_more: false })
    : /sheet-runs|sheet-roster-counts/.test(String(url)) ? respond([])
    : String(url).startsWith('/api/files') ? respond([])
    : /^\/api\/output-schemas(?:\?|$)/.test(String(url)) ? respond([])
    : String(url).includes('output-schemas/') ? respond({ source_lob: 'MEDICAID', version: 1, columns: [] })
    : String(url).includes('catalogue/versions') ? respond([])
    : String(url).includes('mapping-history') ? respond({ items: [], total: 0, page: 1, page_size: 50 })
    : String(url).includes('policy/status') ? respond({ calibration_status: 'insufficient_labelled_data', maximum_false_mapping_rate: .01 })
    : String(url).includes('tier3/') ? respond({ items: [], total: 0 })
    : url.includes('lob-targets') ? respond([]) : respond([column])));
});

async function navigate(hash: string) {
  await act(async () => { window.location.hash = hash; window.dispatchEvent(new HashChangeEvent('hashchange')); });
}

describe('application shell', () => {
  it('groups work, history, and admin links and supports navigation', async () => {
    window.location.hash = 'workspace';
    render(<App />);
    const nav = within(screen.getByRole('navigation', { name: 'Main navigation' }));
    for (const [group, names] of [
      ['Workspace', ['Process a File', 'Review Headers', 'Map Columns']],
      ['Observability', ['File Lifecycle']],
      ['History', ['Header History', 'Past Mappings']],
      ['Admin', ['Standard Columns', 'Tier 3 Review', 'System Information']],
    ] as const) {
      const links = within(nav.getByRole('group', { name: group }));
      expect(links.getAllByRole('link')).toHaveLength(names.length);
      for (const name of names) expect(links.getByRole('link', { name })).toBeVisible();
    }
    expect(screen.getByRole('link', { name: /Mapper Agent/ })).toBeVisible();
    const headerIcon = nav.getByRole('link', { name: 'Header History' }).querySelector('svg');
    const mappingIcon = nav.getByRole('link', { name: 'Past Mappings' }).querySelector('svg');
    expect(headerIcon).toBeInTheDocument();
    expect(mappingIcon).toBeInTheDocument();
    expect(headerIcon?.innerHTML).not.toEqual(mappingIcon?.innerHTML);
    expect(nav.getByRole('link', { name: 'Process a File' })).toHaveAttribute('aria-current', 'page');
    await userEvent.click(nav.getByRole('link', { name: 'File Lifecycle' }));
    expect(await screen.findByRole('heading', { name: 'File Lifecycle' })).toBeVisible();
    expect(screen.queryByLabelText('Roster file')).not.toBeInTheDocument();
    await userEvent.click(nav.getByRole('link', { name: 'Review Headers' }));
    expect(await screen.findByRole('heading', { name: 'Review Headers' })).toBeVisible();
    expect(screen.queryByLabelText('Roster file')).not.toBeInTheDocument();
    await userEvent.click(nav.getByRole('link', { name: 'Map Columns' }));
    expect(await screen.findByRole('heading', { name: 'Map Columns' })).toBeVisible();
    await userEvent.click(nav.getByRole('link', { name: 'Standard Columns' }));
    expect(await screen.findByRole('heading', { name: 'Standard Columns' })).toBeVisible();
    await navigate('history');
    expect(await screen.findByText('No past mappings on this page.')).toBeVisible();
    expect(fetch).toHaveBeenCalledWith('/api/sheet-runs?historical=true&offset=0', expect.anything());
    await navigate('settings');
    expect(screen.getByRole('heading', { name: 'Tier 3 Review' })).toBeVisible();
    expect(document.title).toBe('Tier 3 Review | Mapper Agent');
    expect(screen.getByRole('heading', { name: 'Tier 3 curated memory' })).toBeVisible();
    expect(screen.queryByRole('heading', { name: 'Runtime overview' })).not.toBeInTheDocument();
    await navigate('system');
    expect(screen.getByText('Deterministic memory · human review')).toBeVisible();
  });

  it('renders SQL-backed API records and synthetic labels', async () => {
    window.location.hash = 'canonical'; render(<App />);
    expect(await screen.findByText('MEMBER_ID')).toBeVisible();
    expect(screen.getByText('Synthetic member identifier.')).toBeVisible();
    expect(screen.getByText('1 active columns')).toBeVisible();
  });

  it('shows loading while the catalogue request is pending', () => {
    vi.mocked(fetch).mockImplementation(() => new Promise(() => {}));
    window.location.hash = 'canonical'; render(<App />);
    expect(screen.getByRole('status')).toHaveTextContent('Loading standard columns');
  });

  it('shows an empty state rather than a fake catalogue', async () => {
    vi.mocked(fetch).mockImplementation(() => respond([]));
    window.location.hash = 'canonical'; render(<App />);
    expect(await screen.findByText('No standard columns yet.')).toBeVisible();
  });

  it('shows database failure and can retry successfully', async () => {
    vi.mocked(fetch).mockImplementation((url) => String(url).endsWith('health')
      ? respond({ status: 'ok', database: 'connected' })
    : String(url).includes('sheet-cards') ? respond({ cards: [], has_more: false })
    : /sheet-runs|sheet-roster-counts/.test(String(url)) ? respond([])
    : String(url).startsWith('/api/files') ? respond([])
    : String(url).startsWith('/api/output-schemas?') ? respond([])
    : String(url).includes('output-schemas/') ? respond({ source_lob: 'MEDICAID', version: 1, columns: [] })
    : String(url).includes('catalogue/versions') ? respond([])
    : String(url).includes('mapping-history') ? respond({ items: [], total: 0, page: 1, page_size: 50 }) : respond({}, 503));
    window.location.hash = 'canonical'; render(<App />);
    expect(await screen.findByRole('alert')).toHaveTextContent('database is unavailable');
    vi.mocked(fetch).mockImplementation((url) => /lob-targets|output-schemas/.test(String(url)) ? respond([]) : respond([column]));
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('MEMBER_ID')).toBeVisible();
  });

  it('shows a useful error when the backend cannot be reached', async () => {
    vi.mocked(fetch).mockRejectedValue(new TypeError('Failed to fetch'));
    window.location.hash = 'canonical'; render(<App />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Cannot reach the backend');
  });
});
