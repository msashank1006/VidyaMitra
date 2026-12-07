export function StatusIndicator({ tone = 'info', label }) {
  return (
    <span className={`status-indicator status-indicator--${tone}`}>
      <span className="status-indicator-dot" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

export function GradientCard({ tone = 'ice', interactive = false, className = '', style, children }) {
  const interactiveCls = interactive ? 'card-interactive' : '';
  return (
    <div className={`card card-pastel-${tone} ${interactiveCls} ${className}`.trim()} style={style}>
      {children}
    </div>
  );
}

export function EmptyState({ icon: Icon, title, message, action = null }) {
  return (
    <div className="card card-pastel-lavender" style={{ textAlign: 'center', padding: '2.25rem 1.5rem' }}>
      {Icon && (
        <div className="stat-icon" style={{ margin: '0 auto 0.85rem', width: '52px', height: '52px' }}>
          <Icon size={24} />
        </div>
      )}
      <h2 className="card-title">{title}</h2>
      <p style={{ color: 'var(--text-secondary)', maxWidth: '520px', margin: '0 auto 1.15rem', fontSize: '0.92rem' }}>
        {message}
      </p>
      {action}
    </div>
  );
}
