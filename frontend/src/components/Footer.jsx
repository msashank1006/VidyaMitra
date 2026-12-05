import { useEffect, useState } from 'react';
import { getHealthStatus } from '../services/api';

export default function Footer() {
  const [backendStatus, setBackendStatus] = useState({ state: 'checking', label: 'Checking API...' });

  useEffect(() => {
    let active = true;

    getHealthStatus()
      .then((data) => {
        if (active && data?.status === 'healthy') {
          setBackendStatus({
            state: 'connected',
            label: `API Connected (${data.app_name} v${data.version})`,
          });
        }
      })
      .catch(() => {
        if (active) {
          setBackendStatus({
            state: 'offline',
            label: 'API Offline',
          });
        }
      });

    return () => {
      active = false;
    };
  }, []);

  const dotColor =
    backendStatus.state === 'connected'
      ? 'var(--success)'
      : backendStatus.state === 'offline'
        ? 'var(--warning)'
        : 'var(--text-muted)';

  return (
    <footer className="footer">
      <span>
        <strong>VidyaMitra</strong> — AI-Powered Resume Evaluator, Trainer &amp; Career Planner
      </span>
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem' }}>
        <span
          aria-hidden="true"
          style={{
            width: '8px',
            height: '8px',
            borderRadius: '50%',
            backgroundColor: dotColor,
            display: 'inline-block',
          }}
        />
        <span>{backendStatus.label}</span>
      </span>
    </footer>
  );
}
