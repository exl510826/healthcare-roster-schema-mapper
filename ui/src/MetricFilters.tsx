import { useId } from 'react';

export type FilterOption = { value: string; label: string };

export default function MetricFilters<T>({ label, items, options, value, onChange, matches }: {
  label: string;
  items: readonly T[];
  options: readonly FilterOption[];
  value: string;
  onChange: (value: string) => void;
  matches: (item: T, value: string) => boolean;
}) {
  const counted = options.map(option => ({ ...option, count: items.filter(item => matches(item, option.value)).length }));
  return <MetricFilterCards label={label} options={counted} value={value} onChange={onChange} />;
}

export function MetricFilterCards({ label, options, value, onChange }: {
  label: string;
  options: readonly (FilterOption & { count: number | null })[];
  value: string;
  onChange: (value: string) => void;
}) {
  const id = useId();
  return <div className="overview-summary metric-filters mb-3" role="group" aria-label={label}>
    {options.map(option => <button key={option.value} type="button" className="note-card metric-filter"
      aria-pressed={value === option.value} aria-labelledby={`${id}-${option.value}-label`}
      aria-describedby={`${id}-${option.value}-count`} onClick={() => onChange(option.value)}>
      <strong id={`${id}-${option.value}-count`}>{option.count ?? '—'}</strong>
      <span id={`${id}-${option.value}-label`}>{option.label}</span>
    </button>)}
  </div>;
}
