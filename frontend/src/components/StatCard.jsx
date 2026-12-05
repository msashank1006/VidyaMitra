export default function StatCard({ label, value, helper, icon: Icon }) {
  return (
    <div className="card stat-card">
      <div>
        <div className="stat-label">{label}</div>
        <div className="stat-value">{value}</div>
        {helper && <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>{helper}</div>}
      </div>
      {Icon && (
        <div className="stat-icon">
          <Icon size={20} />
        </div>
      )}
    </div>
  );
}
