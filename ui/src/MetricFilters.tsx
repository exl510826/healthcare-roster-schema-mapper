import { useId } from 'react';
import type { ReactNode } from 'react';

export type FilterOption = { value: string; label: string };

export default function MetricFilters<T>({ label, items, options, value, onChange, matches, leadingFilter }: {
  label: string;
  items: readonly T[];
  options: readonly FilterOption[];
  value: string;
  onChange: (value: string) => void;
  matches: (item: T, value: string) => boolean;
  leadingFilter?: ReactNode;
}) {
  const counted = options.map(option => ({ ...option, count: items.filter(item => matches(item, option.value)).length }));
  return <MetricFilterCards label={label} options={counted} value={value} onChange={onChange} leadingFilter={leadingFilter} />;
}

export function MetricFilterCards({ label, options, value, onChange, leadingFilter }: {
  label: string;
  options: readonly (FilterOption & { count: number | null })[];
  value: string;
  onChange: (value: string) => void;
  leadingFilter?: ReactNode;
}) {
  const id = useId();
  return <div className="overview-summary metric-filters mb-3" role="group" aria-label={label}>
    {leadingFilter}
    {options.map(option => <button key={option.value} type="button" className="note-card metric-filter"
      aria-pressed={value === option.value} aria-labelledby={`${id}-${option.value}-label`}
      aria-describedby={`${id}-${option.value}-count`} onClick={() => onChange(option.value)}>
      <strong id={`${id}-${option.value}-count`}>{option.count ?? '—'}</strong>
      <span id={`${id}-${option.value}-label`}>{option.label}</span>
    </button>)}
  </div>;
}
