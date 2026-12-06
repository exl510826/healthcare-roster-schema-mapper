export default function RosterCardHeading({ filename, rosterId }: { filename?: string; rosterId?: string | null }) {
  return <header className="roster-card-heading">
    <h2 className="mb-0">{filename}</h2>
    <span className="roster-id-badge">Roster ID <strong>{rosterId || 'Not recorded'}</strong></span>
  </header>;
}
