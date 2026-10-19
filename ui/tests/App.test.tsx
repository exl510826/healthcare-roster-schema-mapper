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
    : String(url).includes('sheet-runs') ? respond([])
    : String(url).startsWith('/api/files') ? respond([])
    : String(url).endsWith('/output-schemas') ? respond([])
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
  it('renders all five navigation items and supports navigation', async () => {
    render(<App />);
    expect(within(screen.getByRole('navigation', { name: 'Main navigation' })).getAllByRole('link').map(link => link.textContent?.replace(/^[▦◷≡⚙]/, ''))).toEqual(['Mapping Workspace', 'Header Detection History', 'Mapping History', 'Canonical Columns', 'Settings']);
    for (const name of ['Mapping Workspace', 'Header Detection History', 'Mapping History', 'Canonical Columns', 'Settings']) {
      expect(screen.getByRole('link', { name })).toBeVisible();
    }
    await userEvent.click(screen.getByRole('link', { name: 'Canonical Columns' }));
    expect(await screen.findByRole('heading', { name: 'Canonical Columns' })).toBeVisible();
    await navigate('history');
    expect(await screen.findByText(/No sheet mapping jobs yet/)).toBeVisible();
    await navigate('settings');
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
    expect(screen.getByRole('status')).toHaveTextContent('Loading canonical columns');
  });

  it('shows an empty state rather than a fake catalogue', async () => {
    vi.mocked(fetch).mockImplementation(() => respond([]));
    window.location.hash = 'canonical'; render(<App />);
    expect(await screen.findByText('No canonical columns yet.')).toBeVisible();
  });

  it('shows database failure and can retry successfully', async () => {
    vi.mocked(fetch).mockImplementation((url) => String(url).endsWith('health')
      ? respond({ status: 'ok', database: 'connected' })
    : String(url).includes('sheet-cards') ? respond({ cards: [], has_more: false })
    : String(url).includes('sheet-runs') ? respond([])
    : String(url).startsWith('/api/files') ? respond([])
    : String(url).endsWith('/output-schemas') ? respond([])
    : String(url).includes('output-schemas/') ? respond({ source_lob: 'MEDICAID', version: 1, columns: [] })
    : String(url).includes('catalogue/versions') ? respond([])
    : String(url).includes('mapping-history') ? respond({ items: [], total: 0, page: 1, page_size: 50 }) : respond({}, 503));
    window.location.hash = 'canonical'; render(<App />);
    expect(await screen.findByRole('alert')).toHaveTextContent('database is unavailable');
    vi.mocked(fetch).mockImplementation((url) => String(url).includes('lob-targets') ? respond([]) : respond([column]));
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('MEMBER_ID')).toBeVisible();
  });

  it('shows a useful error when the backend cannot be reached', async () => {
    vi.mocked(fetch).mockRejectedValue(new TypeError('Failed to fetch'));
    window.location.hash = 'canonical'; render(<App />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Cannot reach the backend');
  });
});
