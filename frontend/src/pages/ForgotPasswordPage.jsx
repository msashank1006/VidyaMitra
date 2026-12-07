import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  confirmOtpDispatched,
  forgotPassword,
  getOtpConfig,
  reportOtpDispatchFailed,
} from '../services/api';
import {
  ensureMsg91WidgetReady,
  getWidgetCaptchaState,
  sendWidgetOtp,
} from '../services/msg91Widget';

const FORGOT_CAPTCHA_ID = 'msg91-forgot-captcha';

export default function ForgotPasswordPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [countryCode, setCountryCode] = useState('+91');
  const [mobileLocal, setMobileLocal] = useState('');
  const [otpConfig, setOtpConfig] = useState({ otp_mode: 'test_local', widget_id: '', widget_token_auth: '' });
  const [widgetStatus, setWidgetStatus] = useState('idle');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [statusMessage, setStatusMessage] = useState('');

  useEffect(() => {
    let active = true;
    getOtpConfig()
      .then((cfg) => {
        if (active && cfg?.otp_mode) {
          setOtpConfig(cfg);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const isWidgetMode = otpConfig.otp_mode === 'msg91_widget';

  useEffect(() => {
    if (!isWidgetMode || !otpConfig.widget_id || !otpConfig.widget_token_auth) {
      return;
    }
    let active = true;
    setWidgetStatus('loading');
    ensureMsg91WidgetReady({
      widgetId: otpConfig.widget_id,
      tokenAuth: otpConfig.widget_token_auth,
      captchaRenderId: FORGOT_CAPTCHA_ID,
    })
      .then(() => {
        if (active) setWidgetStatus('ready');
      })
      .catch((err) => {
        if (active) {
          setWidgetStatus('error');
          setError(err?.message || 'Unable to initialize security verification widget.');
        }
      });
    return () => {
      active = false;
    };
  }, [isWidgetMode, otpConfig.widget_id, otpConfig.widget_token_auth]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;
    setError('');
    setStatusMessage('');

    if (!email.trim()) {
      setError('Please enter your registered email address.');
      return;
    }

    const cleanLocalMobile = mobileLocal.replace(/[\s-]+/g, '');
    const fullMobile = isWidgetMode ? `${countryCode}${cleanLocalMobile}` : '';

    if (isWidgetMode && !/^\d{7,15}$/.test(cleanLocalMobile)) {
      setError('Please enter a valid numeric registered mobile number.');
      return;
    }

    setSubmitting(true);
    try {
      if (isWidgetMode) {
        await ensureMsg91WidgetReady({
          widgetId: otpConfig.widget_id,
          tokenAuth: otpConfig.widget_token_auth,
          captchaRenderId: FORGOT_CAPTCHA_ID,
        });
        const captchaState = getWidgetCaptchaState();
        if (captchaState.visible && !captchaState.verified) {
          setError('Please complete the CAPTCHA verification above before requesting an OTP.');
          setSubmitting(false);
          return;
        }
      }

      const result = await forgotPassword({
        email: email.trim(),
        ...(isWidgetMode ? { mobileNumber: fullMobile } : {}),
      });
      if (result.challenge_id) {
        const navState = {
          challengeId: result.challenge_id,
          purpose: 'password_reset',
          expiresInSeconds: result.expires_in_seconds,
          resendCooldownSeconds: result.resend_cooldown_seconds,
          otpMode: result.otp_mode || otpConfig.otp_mode || 'test_local',
        };

        if (navState.otpMode === 'msg91_widget') {
          let widgetResult;
          try {
            widgetResult = await sendWidgetOtp({
              widgetId: otpConfig.widget_id,
              tokenAuth: otpConfig.widget_token_auth,
              captchaRenderId: FORGOT_CAPTCHA_ID,
              mobileNumber: fullMobile,
            });
          } catch (sdkErr) {
            await reportOtpDispatchFailed({
              challengeId: result.challenge_id,
              purpose: 'password_reset',
            }).catch(() => {});
            throw sdkErr;
          }

          const confirmed = await confirmOtpDispatched({
            challengeId: result.challenge_id,
            purpose: 'password_reset',
            widgetReqId: widgetResult.reqId,
          }).catch(() => null);

          navState.expiresInSeconds = confirmed?.expires_in_seconds ?? navState.expiresInSeconds;
          navState.resendCooldownSeconds =
            confirmed?.resend_cooldown_seconds ?? navState.resendCooldownSeconds;
          navState.widgetReqId = widgetResult.reqId;
          navState.widgetId = otpConfig.widget_id;
          navState.widgetTokenAuth = otpConfig.widget_token_auth;
          navState.mobileNumber = fullMobile;
        }

        navigate('/verify-otp', { state: navState });
      } else {
        setStatusMessage(
          result.message ||
            'If an eligible account exists for this email, a recovery OTP has been sent to its registered mobile number.'
        );
      }
    } catch (err) {
      setError(err.message || 'Unable to process recovery request right now.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-container">
      <div className="auth-card">
        <h1 style={{ fontSize: '1.5rem', marginBottom: '0.35rem' }}>Forgot Password</h1>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem', marginBottom: '1.25rem' }}>
          Enter your registered email address to receive a recovery OTP on your verified mobile number.
        </p>

        {statusMessage && (
          <div
            role="status"
            style={{
              padding: '0.8rem 1rem',
              borderRadius: 'var(--radius-sm)',
              background: 'var(--info-bg)',
              color: 'var(--info)',
              fontSize: '0.88rem',
              marginBottom: '1rem',
            }}
          >
            {statusMessage}
          </div>
        )}

        {error && (
          <div
            role="alert"
            style={{
              padding: '0.8rem 1rem',
              borderRadius: 'var(--radius-sm)',
              background: '#fef2f2',
              color: '#b91c1c',
              border: '1px solid #fecaca',
              fontSize: '0.88rem',
              marginBottom: '1rem',
            }}
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label className="form-label" htmlFor="fp-email">Registered Email Address</label>
            <input
              id="fp-email"
              type="email"
              className="form-input"
              placeholder="student@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
              required
            />
          </div>

          {isWidgetMode && (
            <div className="form-group">
              <label className="form-label" htmlFor="fp-mobile">Registered Mobile Number</label>
              <div style={{ display: 'flex', gap: '0.5rem' }}>
                <select
                  aria-label="Country code"
                  className="form-select"
                  style={{ width: '110px', flexShrink: 0 }}
                  value={countryCode}
                  onChange={(e) => setCountryCode(e.target.value)}
                >
                  <option value="+91">+91 (IN)</option>
                  <option value="+1">+1 (US)</option>
                  <option value="+44">+44 (UK)</option>
                </select>
                <input
                  id="fp-mobile"
                  type="tel"
                  className="form-input"
                  placeholder="9876543210"
                  value={mobileLocal}
                  onChange={(e) => setMobileLocal(e.target.value)}
                  autoComplete="tel-national"
                  required
                />
              </div>
            </div>
          )}

          {isWidgetMode && (
            <div className="form-group">
              <div
                id={FORGOT_CAPTCHA_ID}
                style={{ minHeight: widgetStatus === 'loading' ? '40px' : undefined }}
              />
              {widgetStatus === 'loading' && (
                <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.35rem', marginBottom: 0 }}>
                  Loading security verification...
                </p>
              )}
            </div>
          )}

          <button type="submit" className="btn btn-primary" style={{ width: '100%' }} disabled={submitting}>
            {submitting ? 'Sending Recovery OTP...' : 'Send Recovery OTP'}
          </button>
        </form>

        <p style={{ textAlign: 'center', fontSize: '0.86rem', color: 'var(--text-secondary)', marginTop: '1.25rem', marginBottom: 0 }}>
          Remembered your password?{' '}
          <Link to="/login" style={{ color: 'var(--purple-600)', fontWeight: 600 }}>
            Back to Login
          </Link>
        </p>
      </div>
    </div>
  );
}
