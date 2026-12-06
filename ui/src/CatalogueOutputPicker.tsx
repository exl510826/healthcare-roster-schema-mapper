import { useState } from 'react';
import { outputLabel } from './outputSchemaApi';
import type { OutputSchema } from './outputSchemaApi';

const presets = [{ code: 'MEDICARE', name: 'Medicare Provider Roster' }, { code: 'DENTAL', name: 'Dental Provider Roster' }];

export default function CatalogueOutputPicker({ schemas, selected, busy, onSelect, onCreate }: {
  schemas: OutputSchema[]; selected?: string; busy: boolean;
  onSelect: (identifier: string) => void; onCreate: (lob: string, name: string) => Promise<boolean>;
}) {
  const [choice, setChoice] = useState('');
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const options = presets.filter(preset => !schemas.some(schema => schema.source_lob === preset.code));

  return <section className="note-card mb-4" aria-label="Catalogue output format">
    {selected && <label className="catalogue-field">Output format to edit<select className="form-select" value={selected} disabled={busy} onChange={event => onSelect(event.target.value)}>
      {schemas.filter(schema => schema.active).map(schema => <option key={schema.output_schema_id} value={schema.output_schema_id}>{outputLabel(schema)}</option>)}
    </select></label>}
    <details className={selected ? 'mt-3' : undefined}>
      <summary>Add a line of business</summary>
      <p className="mt-3">Create an output format, then add its first standard column and LOB target. The format will then appear on Process a File.</p>
      <form className="catalogue-form-grid" onSubmit={async event => {
        event.preventDefault();
        const details = event.currentTarget.closest('details');
        if (await onCreate(choice === 'custom' ? code : choice, name)) {
          if (details) details.open = false;
          setChoice(''); setCode(''); setName('');
        }
      }}>
        <label className="catalogue-field">Line of business<select className="form-select" required value={choice} disabled={busy} onChange={event => {
          setChoice(event.target.value); setName(options.find(option => option.code === event.target.value)?.name ?? '');
        }}><option value="">Choose a line of business</option>{options.map(option => <option key={option.code} value={option.code}>{option.name.split(' ')[0]}</option>)}<option value="custom">Other</option></select></label>
        {choice === 'custom' && <label className="catalogue-field">LOB code<input className="form-control" required maxLength={60} placeholder="VISION or COMMERCIAL" value={code} disabled={busy} onChange={event => setCode(event.target.value)} /></label>}
        <label className="catalogue-field">Output format name<input className="form-control" required maxLength={120} disabled={busy} value={name} placeholder="Vision Provider Roster" onChange={event => setName(event.target.value)} /></label>
        <div><button className="btn btn-primary" disabled={busy || !choice || !name.trim() || (choice === 'custom' && !code.trim())}>Create output format</button></div>
      </form>
    </details>
  </section>;
}
