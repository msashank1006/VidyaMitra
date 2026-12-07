import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ShieldCheck } from 'lucide-react';
import { AuroraWaveBackdrop } from '../components/MidnightAuroraAssets';
import {
  confirmOtpDispatched,
  getOtpConfig,
  reportOtpDispatchFailed,
  sendOtp,
  verifyOtp,
} from '../services/api';
import { retryWidgetOtp, verifyWidgetOtp, ensureMsg91WidgetReady } from '../services/msg91Widget';

const VERIFY_CAPTCHA_ID = 'msg91-verify-captcha';

function formatCountdown(seconds) {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

export default function OtpVerificationPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const state = location.state || {};

  const [challengeId, setChallengeId] = useState(state.challengeId || '');
  const purpose = state.purpose || 'registration';
  const maskedMobile = state.maskedMobile || '';
  const [otpMode, setOtpMode] = useState(state.otpMode || 'test_local');
  const [widgetReqId, setWidgetReqId] = useState(state.widgetReqId || '');
  const [widgetConfig, setWidgetConfig] = useState({
    widgetId: state.widgetId || '',
    widgetTokenAuth: state.widgetTokenAuth || '',
  });
  const mobileNumber = state.mobileNumber || '';

  const [otp, setOtp] = useState('');
  const [expiresIn, setExpiresIn] = useState(state.expiresInSeconds ?? 300);
  const [cooldown, setCooldown] = useState(state.resendCooldownSeconds ?? 60);
  const [submitting, setSubmitting] = useState(false);
  const [resending, setResending] = useState(false);
  const [verifiedWidgetAuth, setVerifiedWidgetAuth] = useState(null);
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');

  useEffect(() => {
    const timer = setInterval(() => {
      setExpiresIn((prev) => (prev > 0 ? prev - 1 : 0));
      setCooldown((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    let active = true;
    if (otpMode !== 'msg91_widget') return undefined;
    (async () => {
      try {
        let activeConfig = widgetConfig;
        if (!activeConfig.widgetId || !activeConfig.widgetTokenAuth) {
          const cfg = await getOtpConfig();
          if (!active || !cfg) return;
          activeConfig = {
            widgetId: cfg.widget_id || '',
            widgetTokenAuth: cfg.widget_token_auth || '',
          };
          setWidgetConfig(activeConfig);
        }
        if (activeConfig.widgetId && activeConfig.widgetTokenAuth) {
          await ensureMsg91WidgetReady({
            widgetId: activeConfig.widgetId,
            tokenAuth: activeConfig.widgetTokenAuth,
            captchaRenderId: VERIFY_CAPTCHA_ID,
          });
        }
      } catch {
        // Non-blocking pre-mount; interactive actions surface actionable errors
      }
    })();
    return () => {
      active = false;
    };
  }, [otpMode, widgetConfig.widgetId, widgetConfig.widgetTokenAuth]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;
    setError('');
    setInfo('');

    const trimmedOtp = otp.trim();
    if (!challengeId) {
      setError('No active verification challenge found. Please restart the process.');
      return;
    }
    if (!/^\d{6}$/.test(trimmedOtp)) {
      setError('Please enter a valid 6-digit numeric OTP.');
      return;
    }

    setSubmitting(true);
    try {
      let result;
      if (otpMode === 'msg91_widget') {
        let accessToken =
          verifiedWidgetAuth &&
          verifiedWidgetAuth.challengeId === challengeId &&
          verifiedWidgetAuth.otp === trimmedOtp
            ? verifiedWidgetAuth.accessToken
            : '';

        if (!accessToken) {
          let activeConfig = widgetConfig;
          if (!activeConfig.widgetId || !activeConfig.widgetTokenAuth) {
            const cfg = await getOtpConfig().catch(() => null);
            activeConfig = {
              widgetId: cfg?.widget_id || '',
              widgetTokenAuth: cfg?.widget_token_auth || '',
            };
            setWidgetConfig(activeConfig);
          }
          const widgetVerify = await verifyWidgetOtp({
            widgetId: activeConfig.widgetId,
            tokenAuth: activeConfig.widgetTokenAuth,
            otp: trimmedOtp,
            reqId: widgetReqId,
          });
          accessToken = widgetVerify.accessToken;
          setVerifiedWidgetAuth({
            challengeId,
            otp: trimmedOtp,
            accessToken,
          });
        }

        result = await verifyOtp({
          challengeId,
          msg91AccessToken: accessToken,
          purpose,
        });
      } else {
        result = await verifyOtp({
          challengeId,
          otp: trimmedOtp,
          purpose,
        });
      }

      if (purpose === 'registration') {
        navigate('/login', {
          replace: true,
          state: {
            successMessage: result.message || 'Mobile verified! Please sign in.',
          },
        });
      } else {
        navigate('/reset-password', {
          replace: true,
          state: {
            resetToken: result.reset_token,
            expiresInSeconds: result.reset_expires_in_seconds,
          },
        });
      }
    } catch (err) {
      setError(err.message || 'OTP verification failed.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleResend = async () => {
    if (resending || cooldown > 0 || !challengeId) return;
    setError('');
    setInfo('');
    setResending(true);
    try {
      const result = await sendOtp({ challengeId, purpose });
      const activeMode = result.otp_mode || otpMode;
      if (result.otp_mode) {
        setOtpMode(result.otp_mode);
      }

      let nextExpiresIn = result.expires_in_seconds ?? 300;
      let nextCooldown = result.resend_cooldown_seconds ?? 60;
      const nextChallengeId = result.challenge_id || challengeId;

      if (activeMode === 'msg91_widget') {
        let activeConfig = widgetConfig;
        if (!activeConfig.widgetId || !activeConfig.widgetTokenAuth) {
          const cfg = await getOtpConfig().catch(() => null);
          activeConfig = {
            widgetId: cfg?.widget_id || '',
            widgetTokenAuth: cfg?.widget_token_auth || '',
          };
          setWidgetConfig(activeConfig);
        }
        let retryResult;
        try {
          retryResult = await retryWidgetOtp({
            widgetId: activeConfig.widgetId,
            tokenAuth: activeConfig.widgetTokenAuth,
            captchaRenderId: VERIFY_CAPTCHA_ID,
            reqId: widgetReqId,
            mobileNumber,
          });
        } catch (sdkErr) {
          await reportOtpDispatchFailed({
            challengeId: nextChallengeId,
            purpose,
          }).catch(() => {});
          setCooldown(0);
          throw sdkErr;
        }

        const confirmed = await confirmOtpDispatched({
          challengeId: nextChallengeId,
          purpose,
          widgetReqId: retryResult.reqId,
        }).catch(() => null);

        nextExpiresIn = confirmed?.expires_in_seconds ?? nextExpiresIn;
        nextCooldown = confirmed?.resend_cooldown_seconds ?? nextCooldown;
        if (retryResult.reqId) {
          setWidgetReqId(retryResult.reqId);
        }
      }

      if (result.challenge_id) {
        setChallengeId(result.challenge_id);
      }
      setVerifiedWidgetAuth(null);
      setExpiresIn(nextExpiresIn);
      setCooldown(nextCooldown);
      setInfo(result.message || 'A new verification code has been dispatched.');
    } catch (err) {
      setError(err.message || 'Unable to resend OTP right now.');
    } finally {
      setResending(false);
    }
  };

  return (
    <div className="auth-container">
      <AuroraWaveBackdrop variant="auth" />
      <div className="auth-card" style={{ borderTopColor: 'var(--neon-cyan)' }}>
        <span className="badge badge-info" style={{ marginBottom: '0.65rem' }}>
          <ShieldCheck size={14} />
          <span>SMS Security Verification</span>
        </span>
        <h1 style={{ fontSize: '1.5rem', marginBottom: '0.35rem' }}>Mobile SMS OTP Verification</h1>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem', marginBottom: '1rem' }}>
          Enter the 6-digit verification code sent to{' '}
          <strong>{maskedMobile || 'your registered mobile number'}</strong>.
        </p>

        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            fontSize: '0.84rem',
            color: 'var(--text-secondary)',
            marginBottom: '1rem',
            padding: '0.65rem 0.9rem',
            background: 'var(--ice-white)',
            border: '1px solid var(--border-color)',
            borderRadius: 'var(--radius-sm)',
          }}
        >
          <span>Expires in: <strong>{formatCountdown(expiresIn)}</strong></span>
          <span>Resend in: <strong>{cooldown > 0 ? `${cooldown}s` : 'Ready'}</strong></span>
        </div>

        {info && (
          <div role="status" className="alert-banner alert-info">
            {info}
          </div>
        )}

        {error && (
          <div role="alert" className="alert-banner alert-error">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label className="form-label" htmlFor="otp-code">6-Digit OTP</label>
            <input
              id="otp-code"
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              className="form-input"
              placeholder="Enter 6-digit code"
              value={otp}
              onChange={(e) => setOtp(e.target.value.replace(/\D/g, '').slice(0, 6))}
              style={{ letterSpacing: '0.25em', fontWeight: 700, fontSize: '1.1rem' }}
              required
            />
          </div>

          {otpMode === 'msg91_widget' && (
            <div id={VERIFY_CAPTCHA_ID} style={{ marginBottom: '0.75rem' }} />
          )}

          <button
            type="submit"
            className="btn btn-primary"
            style={{ width: '100%', marginBottom: '0.75rem' }}
            disabled={submitting || expiresIn === 0}
          >
            {submitting ? 'Verifying...' : 'Verify OTP'}
          </button>

          <button
            type="button"
            className="btn btn-secondary"
            style={{ width: '100%' }}
            onClick={handleResend}
            disabled={resending || cooldown > 0 || !challengeId}
          >
            {resending
              ? 'Resending...'
              : cooldown > 0
                ? `Resend OTP (${cooldown}s)`
                : 'Resend OTP'}
          </button>
        </form>

        <p style={{ textAlign: 'center', fontSize: '0.86rem', color: 'var(--text-secondary)', marginTop: '1.25rem', marginBottom: 0 }}>
          <Link to="/login" style={{ color: 'var(--purple-600)', fontWeight: 600 }}>
            Back to Login
          </Link>
        </p>
      </div>
    </div>
  );
}
