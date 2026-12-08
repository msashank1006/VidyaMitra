import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { getApiStatusSnapshot, refreshBackendHealth, subscribeApiStatus } from '../services/api';

export default function ApiStatusBanner() {
  const { sessionNotice } = useAuth();
  const [apiStatus, setApiStatus] = useState(() => getApiStatusSnapshot());
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    return subscribeApiStatus(setApiStatus);
  }, []);

  const isInterrupted =
    apiStatus.state === 'starting' ||
    apiStatus.state === 'reconnecting' ||
    apiStatus.state === 'offline' ||
    apiStatus.state === 'degraded' ||
    apiStatus.state === 'unavailable';

  if (!isInterrupted && !sessionNotice) {
    return null;
  }

  const handleRetryNow = async () => {
    if (checking) return;
    setChecking(true);
    try {
      await refreshBackendHealth();
    } catch {
      // Status listeners already updated cleanly
    } finally {
      setChecking(false);
    }
  };

  return (
    <div
      role="status"
      aria-live="polite"
      className="alert-banner alert-warning"
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: '0.75rem',
        flexWrap: 'wrap',
        marginBottom: '1rem',
      }}
    >
      <span>{sessionNotice || apiStatus.label}</span>
      <button
        type="button"
        className="btn btn-secondary"
        style={{ padding: '0.35rem 0.75rem', fontSize: '0.8rem' }}
        onClick={handleRetryNow}
        disabled={checking}
      >
        <RefreshCw size={14} />
        <span>{checking ? 'Checking...' : 'Check Now'}</span>
      </button>
    </div>
  );
}
