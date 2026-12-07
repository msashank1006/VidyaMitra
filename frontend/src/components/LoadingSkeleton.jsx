export function SkeletonBlock({ width = '100%', height = '16px', radius = '8px', style }) {
  return (
    <div
      className="skeleton-shimmer"
      aria-hidden="true"
      style={{
        width,
        height,
        borderRadius: radius,
        ...style,
      }}
    />
  );
}

export function DashboardSkeleton() {
  return (
    <div role="status" aria-label="Loading dashboard workspace" aria-busy="true">
      <div className="card skeleton-banner" style={{ marginBottom: '1.5rem', padding: '1.75rem' }}>
        <SkeletonBlock width="240px" height="28px" style={{ marginBottom: '0.75rem' }} />
        <SkeletonBlock width="380px" height="16px" style={{ maxWidth: '85%' }} />
      </div>

      <div className="grid-4" style={{ marginBottom: '1.5rem' }}>
        {[1, 2, 3, 4].map((idx) => (
          <div key={idx} className="card" style={{ minHeight: '116px' }}>
            <SkeletonBlock width="55%" height="12px" style={{ marginBottom: '0.85rem' }} />
            <SkeletonBlock width="42%" height="26px" style={{ marginBottom: '0.65rem' }} />
            <SkeletonBlock width="78%" height="11px" />
          </div>
        ))}
      </div>

      <div className="grid-3">
        {[1, 2, 3].map((idx) => (
          <div key={idx} className="card" style={{ minHeight: '220px' }}>
            <SkeletonBlock width="60%" height="16px" style={{ marginBottom: '1rem' }} />
            <SkeletonBlock width="100%" height="140px" radius="12px" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function CardGridSkeleton({ count = 2, height = '160px' }) {
  return (
    <div role="status" aria-label="Loading content" aria-busy="true" className={count === 3 ? 'grid-3' : 'grid-2'}>
      {Array.from({ length: count }).map((_, idx) => (
        <div key={idx} className="card" style={{ minHeight: height }}>
          <SkeletonBlock width="50%" height="18px" style={{ marginBottom: '0.9rem' }} />
          <SkeletonBlock width="100%" height="14px" style={{ marginBottom: '0.55rem' }} />
          <SkeletonBlock width="84%" height="14px" style={{ marginBottom: '0.55rem' }} />
          <SkeletonBlock width="68%" height="14px" />
        </div>
      ))}
    </div>
  );
}
