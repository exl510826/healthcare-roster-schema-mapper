import type { MappingDates, SheetCard } from './sheetWorkflowApi';

const formatter = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });

export function SheetDate({ label, value }: { label: string; value?: string | null }) {
  const date = value && new Date(/(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : `${value}Z`);
  return <span className="d-block small">{label}{' '}{date && !Number.isNaN(date.getTime())
    ? <time dateTime={date.toISOString()}>{formatter.format(date)}</time>
    : 'Not recorded'}</span>;
}

export function HeaderDate({ card }: { card: SheetCard }) {
  if (card.header_status === 'rejected') return <SheetDate label="Sheet rejected" value={card.sheet_rejected_at} />;
  if (card.header_status === 'headers_saved') return <SheetDate label="Headers saved" value={card.headers_saved_at} />;
  if (card.header_status === 'extracted_unconfirmed') return <SheetDate label="Headers extracted" value={card.headers_extracted_at} />;
  return <SheetDate label="Uploaded" value={card.uploaded_at} />;
}

export function MappingSheetDates({ mapping }: { mapping: MappingDates }) {
  return <>
    {mapping.processed_at && <SheetDate label="Mapping processed" value={mapping.processed_at} />}
    {mapping.status === 'approved' && <SheetDate label="Mapping approved" value={mapping.approved_at} />}
    {mapping.status === 'failed' && <SheetDate label="Mapping failed" value={mapping.updated_at} />}
    {mapping.status === 'draft' && !mapping.processed_at && <SheetDate label="Draft created" value={mapping.created_at} />}
    {['queued', 'running'].includes(mapping.status) && <SheetDate label="Mapping requested" value={mapping.created_at} />}
  </>;
}
