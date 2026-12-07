import { useId } from 'react';

export function BrandLogoMark() {
  const id = useId();
  return (
    <span className="brand-badge" aria-hidden="true">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
        <defs>
          <linearGradient id={`vm-logo-${id}`} x1="2" y1="2" x2="22" y2="22" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#22D3EE" />
            <stop offset="55%" stopColor="#8B5CF6" />
            <stop offset="100%" stopColor="#EDE9FE" />
          </linearGradient>
        </defs>
        <path
          d="M4 17.5L9.5 6.5L13.2 13.5L16.5 8.5L20 17.5"
          stroke={`url(#vm-logo-${id})`}
          strokeWidth="2.3"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="16.5" cy="5.5" r="1.7" fill="#22D3EE" />
      </svg>
    </span>
  );
}

export function AuroraWaveBackdrop({ variant = 'banner' }) {
  const id = useId();
  return (
    <svg
      className={`aurora-waves aurora-waves-${variant}`}
      viewBox="0 0 960 280"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={`aw-1-${id}`} x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="#312E81" stopOpacity="0.45" />
          <stop offset="50%" stopColor="#8B5CF6" stopOpacity="0.32" />
          <stop offset="100%" stopColor="#22D3EE" stopOpacity="0.38" />
        </linearGradient>
        <linearGradient id={`aw-2-${id}`} x1="0%" y1="100%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="#22D3EE" stopOpacity="0.22" />
          <stop offset="55%" stopColor="#8B5CF6" stopOpacity="0.26" />
          <stop offset="100%" stopColor="#312E81" stopOpacity="0.18" />
        </linearGradient>
      </defs>
      <path
        d="M0,185 C190,115 340,255 560,165 C740,92 840,140 960,85 L960,280 L0,280 Z"
        fill={`url(#aw-1-${id})`}
      />
      <path
        d="M0,225 C220,160 410,275 630,195 C790,138 880,175 960,132 L960,280 L0,280 Z"
        fill={`url(#aw-2-${id})`}
      />
      <path
        d="M0,160 C210,95 390,220 620,130 C770,72 875,112 960,64"
        fill="none"
        stroke="#22D3EE"
        strokeOpacity="0.28"
        strokeWidth="2"
      />
    </svg>
  );
}

export function CareerJourneyBannerIllustration() {
  const id = useId();
  return (
    <div className="welcome-illustration-wrap" aria-hidden="true">
      <svg className="welcome-illustration" viewBox="0 0 360 190" fill="none">
        <defs>
          <linearGradient id={`mtn-back-${id}`} x1="0" y1="40" x2="320" y2="190" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#312E81" stopOpacity="0.88" />
            <stop offset="100%" stopColor="#101D35" stopOpacity="0.95" />
          </linearGradient>
          <linearGradient id={`mtn-front-${id}`} x1="40" y1="65" x2="340" y2="190" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#4338CA" stopOpacity="0.72" />
            <stop offset="65%" stopColor="#1E1B4B" stopOpacity="0.92" />
            <stop offset="100%" stopColor="#101D35" stopOpacity="0.98" />
          </linearGradient>
          <linearGradient id={`path-glow-${id}`} x1="28" y1="168" x2="262" y2="48" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#8B5CF6" />
            <stop offset="55%" stopColor="#22D3EE" />
            <stop offset="100%" stopColor="#CCFBF1" />
          </linearGradient>
          <radialGradient id={`aurora-orb-${id}`} cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#22D3EE" stopOpacity="0.38" />
            <stop offset="55%" stopColor="#8B5CF6" stopOpacity="0.16" />
            <stop offset="100%" stopColor="#101D35" stopOpacity="0" />
          </radialGradient>
        </defs>

        {/* Ambient aurora glow */}
        <circle cx="255" cy="68" r="78" fill={`url(#aurora-orb-${id})`} />
        <circle cx="95" cy="48" r="2" fill="#EDE9FE" fillOpacity="0.7" />
        <circle cx="148" cy="30" r="1.5" fill="#22D3EE" fillOpacity="0.8" />
        <circle cx="315" cy="38" r="2" fill="#22D3EE" fillOpacity="0.65" />
        <circle cx="44" cy="76" r="1.5" fill="#EDE9FE" fillOpacity="0.55" />

        {/* Layered mountain silhouettes */}
        <path
          d="M12 182 L94 94 L154 136 L248 52 L348 182 Z"
          fill={`url(#mtn-back-${id})`}
          stroke="rgba(237, 233, 254, 0.14)"
          strokeWidth="1"
        />
        <path
          d="M0 184 L68 118 L126 154 L196 102 L272 184 Z"
          fill={`url(#mtn-front-${id})`}
          stroke="rgba(34, 211, 238, 0.18)"
          strokeWidth="1"
        />

        {/* Subtle ridge highlight */}
        <path
          d="M248 52 L224 98 L244 92 L262 108 L248 52 Z"
          fill="#EDE9FE"
          fillOpacity="0.16"
        />

        {/* Winding ascending career path */}
        <path
          d="M28 172 C78 164, 92 138, 134 136 C174 134, 184 96, 218 90 C236 86, 242 66, 248 54"
          stroke={`url(#path-glow-${id})`}
          strokeWidth="3.5"
          strokeLinecap="round"
          strokeDasharray="6 4"
        />

        {/* Milestone nodes along path */}
        <circle cx="72" cy="156" r="4.5" fill="#101D35" stroke="#8B5CF6" strokeWidth="2.5" />
        <circle cx="144" cy="134" r="4.5" fill="#101D35" stroke="#22D3EE" strokeWidth="2.5" />
        <circle cx="212" cy="92" r="4.5" fill="#101D35" stroke="#22D3EE" strokeWidth="2.5" />

        {/* Summit destination flag */}
        <line x1="248" y1="52" x2="248" y2="20" stroke="#F0F5FA" strokeWidth="2.2" strokeLinecap="round" />
        <path
          d="M248 21 L282 29 L248 39 Z"
          fill="#22D3EE"
        />
        <path
          d="M248 21 L272 27 L248 33 Z"
          fill="#CCFBF1"
          fillOpacity="0.65"
        />
        <circle cx="248" cy="52" r="5.5" fill="#22D3EE" fillOpacity="0.3" />
        <circle cx="248" cy="52" r="3" fill="#CCFBF1" />
      </svg>
    </div>
  );
}
