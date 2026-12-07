const TONE_CLASS = {
  ice: 'card-pastel-ice',
  lavender: 'card-pastel-lavender',
  mint: 'card-pastel-mint',
  peach: 'card-pastel-peach',
};

export default function StatCard({ label, value, helper, icon: Icon, tone = 'ice' }) {
  const toneClass = TONE_CLASS[tone] || 'card-pastel-ice';

  return (
    <div className={`card stat-card ${toneClass}`}>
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
