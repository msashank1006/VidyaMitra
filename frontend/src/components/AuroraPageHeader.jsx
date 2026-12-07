import { useId } from 'react';
import { AuroraWaveBackdrop } from './MidnightAuroraAssets';

function PageVectorIllustration({ type = 'default' }) {
  const id = useId();
  return (
    <div className="aurora-header-art" aria-hidden="true">
      <svg width="112" height="84" viewBox="0 0 112 84" fill="none">
        <defs>
          <linearGradient id={`hdr-grad-${id}`} x1="0" y1="0" x2="112" y2="84" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#22D3EE" />
            <stop offset="55%" stopColor="#8B5CF6" />
            <stop offset="100%" stopColor="#EDE9FE" />
          </linearGradient>
        </defs>
        <circle cx="58" cy="42" r="34" fill="rgba(255,255,255,0.08)" stroke="rgba(34,211,238,0.28)" />
        {type === 'resume' && (
          <>
            <rect x="34" y="16" width="40" height="52" rx="6" fill="rgba(16,29,53,0.72)" stroke="#22D3EE" strokeWidth="2" />
            <line x1="42" y1="28" x2="66" y2="28" stroke="#EDE9FE" strokeWidth="2.5" strokeLinecap="round" />
            <line x1="42" y1="37" x2="62" y2="37" stroke="#8B5CF6" strokeWidth="2.5" strokeLinecap="round" />
            <line x1="42" y1="46" x2="58" y2="46" stroke="#22D3EE" strokeWidth="2.5" strokeLinecap="round" />
            <line x1="28" y1="42" x2="80" y2="42" stroke="#10B981" strokeWidth="2" strokeDasharray="3 2" />
          </>
        )}
        {type === 'report' && (
          <>
            <rect x="28" y="20" width="56" height="44" rx="7" fill="rgba(16,29,53,0.72)" stroke="#10B981" strokeWidth="2" />
            <rect x="38" y="42" width="7" height="14" rx="2" fill="#22D3EE" />
            <rect x="51" y="34" width="7" height="22" rx="2" fill="#8B5CF6" />
            <rect x="64" y="28" width="7" height="28" rx="2" fill="#10B981" />
          </>
        )}
        {type === 'skills' && (
          <>
            <circle cx="56" cy="42" r="22" stroke="#22D3EE" strokeWidth="2" />
            <circle cx="56" cy="42" r="12" stroke="#8B5CF6" strokeWidth="2" />
            <circle cx="56" cy="42" r="4" fill="#10B981" />
            <circle cx="84" cy="22" r="4" fill="#22D3EE" />
            <circle cx="28" cy="60" r="4" fill="#FB923C" />
            <line x1="65" y1="35" x2="81" y2="24" stroke="#EDE9FE" strokeWidth="1.6" />
            <line x1="47" y1="49" x2="31" y2="58" stroke="#EDE9FE" strokeWidth="1.6" />
          </>
        )}
        {type === 'interview' && (
          <>
            <rect x="47" y="18" width="18" height="30" rx="9" fill="rgba(16,29,53,0.72)" stroke="#22D3EE" strokeWidth="2" />
            <path d="M39 38C39 47.5 46.5 54 56 54C65.5 54 73 47.5 73 38" stroke="#8B5CF6" strokeWidth="2.2" strokeLinecap="round" />
            <line x1="56" y1="54" x2="56" y2="65" stroke="#EDE9FE" strokeWidth="2.2" strokeLinecap="round" />
            <line x1="45" y1="65" x2="67" y2="65" stroke="#22D3EE" strokeWidth="2.2" strokeLinecap="round" />
          </>
        )}
        {type === 'planner' && (
          <>
            <path d="M22 64L46 30L64 50L78 34L94 64Z" fill="rgba(16,29,53,0.72)" stroke="#22D3EE" strokeWidth="2" />
            <line x1="78" y1="34" x2="78" y2="17" stroke="#EDE9FE" strokeWidth="2" />
            <path d="M78 17L93 22L78 27Z" fill="#10B981" />
          </>
        )}
        {type === 'roadmap' && (
          <>
            <path d="M26 60C44 58 44 26 62 26C80 26 78 56 90 56" stroke={`url(#hdr-grad-${id})`} strokeWidth="3" strokeLinecap="round" />
            <circle cx="26" cy="60" r="5" fill="#10B981" />
            <circle cx="60" cy="26" r="5" fill="#22D3EE" />
            <circle cx="90" cy="56" r="5" fill="#FB923C" />
          </>
        )}
        {type === 'progress' && (
          <>
            <path d="M26 58L44 44L58 50L82 24" stroke="#22D3EE" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
            <path d="M72 24H82V34" stroke="#10B981" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="44" cy="44" r="4" fill="#8B5CF6" />
            <circle cx="58" cy="50" r="4" fill="#FB923C" />
          </>
        )}
        {type === 'assistant' && (
          <>
            <rect x="33" y="22" width="46" height="36" rx="12" fill="rgba(16,29,53,0.78)" stroke="#22D3EE" strokeWidth="2" />
            <circle cx="47" cy="39" r="3.5" fill="#22D3EE" />
            <circle cx="65" cy="39" r="3.5" fill="#8B5CF6" />
            <path d="M48 49H64" stroke="#CCFBF1" strokeWidth="2.2" strokeLinecap="round" />
            <line x1="56" y1="14" x2="56" y2="22" stroke="#8B5CF6" strokeWidth="2" />
            <circle cx="56" cy="13" r="3" fill="#22D3EE" />
          </>
        )}
        {type === 'profile' && (
          <>
            <circle cx="56" cy="31" r="11" fill="rgba(16,29,53,0.75)" stroke="#22D3EE" strokeWidth="2" />
            <path d="M35 64C38 51 46 46 56 46C66 46 74 51 77 64" stroke="#8B5CF6" strokeWidth="2.4" strokeLinecap="round" />
          </>
        )}
        {(type === 'settings' || type === 'shield' || type === 'default') && (
          <>
            <path
              d="M56 17L78 26V42C78 55 68.5 64.5 56 69C43.5 64.5 34 55 34 42V26L56 17Z"
              fill="rgba(16,29,53,0.75)"
              stroke="#22D3EE"
              strokeWidth="2"
            />
            <path d="M47 42L53 48L66 35" stroke="#10B981" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
          </>
        )}
      </svg>
    </div>
  );
}

export default function AuroraPageHeader({
  title,
  subtitle = '',
  badge = '',
  theme = 'indigo',
  illustration = 'default',
  action = null,
  stats = [],
}) {
  return (
    <section className={`aurora-page-header aurora-header--${theme}`}>
      <AuroraWaveBackdrop variant="header" />
      <div className="aurora-header-main">
        {badge && <span className="welcome-kicker">{badge}</span>}
        <h1 className="aurora-header-title">{title}</h1>
        {subtitle && <p className="aurora-header-subtitle">{subtitle}</p>}
        {stats.length > 0 && (
          <div className="aurora-header-stats">
            {stats.map((s) => (
              <span key={s.label} className="aurora-header-stat-pill">
                <strong>{s.value}</strong> {s.label}
              </span>
            ))}
          </div>
        )}
        {action && <div className="aurora-header-action">{action}</div>}
      </div>
      <PageVectorIllustration type={illustration} />
    </section>
  );
}
