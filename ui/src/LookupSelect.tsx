import { useId, useState } from 'react';

export type LookupOption = { id: string; name: string; detail?: string };

export default function LookupSelect({ label, value, options, onChange, disabled = false, historicalName, searchable = true }: {
  label: string; value: string; options: LookupOption[]; onChange: (value: string) => void; disabled?: boolean; historicalName?: string; searchable?: boolean;
}) {
  const [search, setSearch] = useState('');
  const id = useId();
  const visible = options.filter(option => !searchable || option.id === value ||
    `${option.name} ${option.id} ${option.detail || ''}`.toLowerCase().includes(search.toLowerCase()));
  const selected = options.find(option => option.id === value);
  return <div className="lookup-select">
    {searchable && <><label className="visually-hidden" htmlFor={`${id}-search`}>Search {label}</label>
    <input id={`${id}-search`} className="form-control form-control-sm mb-2" type="search"
      value={search} onChange={event => setSearch(event.target.value)} disabled={disabled}
      placeholder="Search name, ID or keyword…" autoComplete="off" /></>}
    <label className="visually-hidden" htmlFor={`${id}-select`}>{label}</label>
    <select id={`${id}-select`} className="form-select form-select-sm" value={value}
      onChange={event => onChange(event.target.value)} disabled={disabled}>
      <option value="">Choose…</option>
      {value && !selected && <option value={value} disabled>{historicalName ? `${historicalName} (inactive)` : `Unavailable selection · ${value}`}</option>}
      {visible.map(option => <option key={option.id} value={option.id}>{option.name}</option>)}
    </select>
    {selected?.detail && <div className="lookup-detail">{selected.detail}</div>}
    {search && visible.length === 0 && <small>No matching options.</small>}
  </div>;
}
