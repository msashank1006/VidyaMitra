import { useEffect, useRef, useState } from 'react';
import { getApiStatusSnapshot, refreshBackendHealth, subscribeApiStatus } from '../services/api';

const RECOVERY_INTERVALS_MS = [4000, 6000, 10000, 15000];
const CONNECTED_KEEPALIVE_MS = 60000;

export default function Footer() {
  const [backendStatus, setBackendStatus] = useState(() => getApiStatusSnapshot());
  const timerRef = useRef(null);
  const failureCountRef = useRef(0);

  useEffect(() => {
    let mounted = true;

    const unsubscribe = subscribeApiStatus((snapshot) => {
      if (mounted) {
        setBackendStatus(snapshot);
      }
    });

    const clearScheduled = () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };

    const isTabVisible = () =>
      typeof document === 'undefined' || document.visibilityState !== 'hidden';

    const scheduleNext = (delayMs) => {
      clearScheduled();
      if (!mounted || !isTabVisible()) return;
      timerRef.current = setTimeout(() => {
        runHealthCheck();
      }, delayMs);
    };

    const runHealthCheck = async () => {
      if (!mounted || !isTabVisible()) return;
      try {
        const data = await refreshBackendHealth();
        if (!mounted) return;
        if (data?.status === 'healthy' || data?.status === 'alive') {
          failureCountRef.current = 0;
          scheduleNext(CONNECTED_KEEPALIVE_MS);
        } else {
          const idx = Math.min(failureCountRef.current, RECOVERY_INTERVALS_MS.length - 1);
          failureCountRef.current += 1;
          scheduleNext(RECOVERY_INTERVALS_MS[idx]);
        }
      } catch {
        if (!mounted) return;
        const idx = Math.min(failureCountRef.current, RECOVERY_INTERVALS_MS.length - 1);
        failureCountRef.current += 1;
        scheduleNext(RECOVERY_INTERVALS_MS[idx]);
      }
    };

    const handleVisibilityChange = () => {
      if (!mounted) return;
      if (isTabVisible()) {
        runHealthCheck();
      } else {
        clearScheduled();
      }
    };

    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
      document.addEventListener('visibilitychange', handleVisibilityChange);
    }

    runHealthCheck();

    return () => {
      mounted = false;
      clearScheduled();
      if (typeof document !== 'undefined' && typeof document.removeEventListener === 'function') {
        document.removeEventListener('visibilitychange', handleVisibilityChange);
      }
      unsubscribe();
    };
  }, []);

  const dotColor =
    backendStatus.state === 'connected'
      ? 'var(--success)'
      : backendStatus.state === 'offline' ||
          backendStatus.state === 'unavailable' ||
          backendStatus.state === 'degraded' ||
          backendStatus.state === 'starting' ||
          backendStatus.state === 'reconnecting'
        ? 'var(--warning)'
        : 'var(--text-muted)';

  return (
    <footer className="footer">
      <span>
        <strong>VidyaMitra</strong> — AI-Powered Resume Evaluator, Trainer &amp; Career Planner
      </span>
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem' }} data-testid="api-status-indicator">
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
