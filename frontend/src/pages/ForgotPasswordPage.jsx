import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Eye, EyeOff, KeyRound, LockKeyhole, ShieldCheck } from 'lucide-react';
import { AuroraWaveBackdrop } from '../components/MidnightAuroraAssets';
import {
  confirmOtpDispatched,
  forgotPassword,
  getOtpConfig,
  reportOtpDispatchFailed,
  resetPassword,
  sendOtp,
  verifyOtp,
} from '../services/api';
import {
  ensureMsg91WidgetReady,
  getWidgetCaptchaState,
  retryWidgetOtp,
  sendWidgetOtp,
  verifyWidgetOtp,
} from '../services/msg91Widget';

const FORGOT_CAPTCHA_ID = 'msg91-forgot-captcha';

function formatCountdown(seconds) {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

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

  // Inline OTP verification section state
  const [otpStepOpen, setOtpStepOpen] = useState(false);
  const [challengeId, setChallengeId] = useState('');
  const [activeOtpMode, setActiveOtpMode] = useState('test_local');
  const [widgetReqId, setWidgetReqId] = useState('');
  const [verifiedMobile, setVerifiedMobile] = useState('');
  const [otp, setOtp] = useState('');
  const [expiresIn, setExpiresIn] = useState(300);
  const [cooldown, setCooldown] = useState(60);
  const [verifyingOtp, setVerifyingOtp] = useState(false);
  const [resendingOtp, setResendingOtp] = useState(false);
  const [verifiedWidgetAuth, setVerifiedWidgetAuth] = useState(null);

  // Inline new-password reset section state (shown only after OTP verification succeeds)
  const [resetToken, setResetToken] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [resettingPassword, setResettingPassword] = useState(false);

  useEffect(() => {
    if (!otpStepOpen) return undefined;
    const timer = setInterval(() => {
      setExpiresIn((prev) => (prev > 0 ? prev - 1 : 0));
      setCooldown((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [otpStepOpen]);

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

      const resolvedMode = result.otp_mode || otpConfig.otp_mode || 'test_local';
      let nextExpiresIn = result.expires_in_seconds ?? 300;
      let nextCooldown = result.resend_cooldown_seconds ?? 60;
      let nextReqId = '';

      if (result.challenge_id && resolvedMode === 'msg91_widget') {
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

        nextExpiresIn = confirmed?.expires_in_seconds ?? nextExpiresIn;
        nextCooldown = confirmed?.resend_cooldown_seconds ?? nextCooldown;
        nextReqId = widgetResult.reqId || '';
      }

      setChallengeId(result.challenge_id || '');
      setActiveOtpMode(resolvedMode);
      setWidgetReqId(nextReqId);
      setVerifiedMobile(fullMobile);
      setVerifiedWidgetAuth(null);
      setResetToken('');
      setNewPassword('');
      setConfirmPassword('');
      setOtp('');
      setExpiresIn(nextExpiresIn);
      setCooldown(nextCooldown);
      setOtpStepOpen(true);
      setStatusMessage(
        result.challenge_id
          ? 'Recovery OTP sent. Enter the 6-digit verification code below to reset your password.'
          : result.message ||
              'If an eligible account exists for this email, a recovery OTP has been sent to its registered mobile number.'
      );
    } catch (err) {
      setError(err.message || 'Unable to process recovery request right now.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleVerifyOtp = async (e) => {
    e.preventDefault();
    if (verifyingOtp) return;
    setError('');

    const trimmedOtp = otp.trim();
    if (!/^\d{6}$/.test(trimmedOtp)) {
      setError('Please enter a valid 6-digit numeric OTP.');
      return;
    }

    if (!challengeId) {
      setError(
        'Invalid or expired recovery OTP. Confirm your email and mobile are registered and mobile-verified, or create a new account first.'
      );
      return;
    }

    setVerifyingOtp(true);
    try {
      let result;
      if (activeOtpMode === 'msg91_widget') {
        let accessToken =
          verifiedWidgetAuth &&
          verifiedWidgetAuth.challengeId === challengeId &&
          verifiedWidgetAuth.otp === trimmedOtp
            ? verifiedWidgetAuth.accessToken
            : '';

        if (!accessToken) {
          let activeCfg = otpConfig;
          if (!activeCfg.widget_id || !activeCfg.widget_token_auth) {
            const cfg = await getOtpConfig().catch(() => null);
            if (cfg?.otp_mode) {
              activeCfg = cfg;
              setOtpConfig(cfg);
            }
          }
          const widgetVerify = await verifyWidgetOtp({
            widgetId: activeCfg.widget_id,
            tokenAuth: activeCfg.widget_token_auth,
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
          purpose: 'password_reset',
        });
      } else {
        result = await verifyOtp({
          challengeId,
          otp: trimmedOtp,
          purpose: 'password_reset',
        });
      }

      if (!result?.reset_token) {
        setError('Password reset authorization token was not returned. Please verify OTP again.');
        return;
      }

      setResetToken(result.reset_token);
      setError('');
      setStatusMessage('OTP verified. Enter and confirm your new password below.');
    } catch (err) {
      setError(err.message || 'OTP verification failed.');
    } finally {
      setVerifyingOtp(false);
    }
  };

  const handleResetPassword = async (e) => {
    e.preventDefault();
    if (resettingPassword) return;
    setError('');

    if (!resetToken) {
      setError('Password reset authorization is missing or expired. Please restart recovery.');
      return;
    }
    if (newPassword.length < 12) {
      setError('New password must be at least 12 characters long.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('New Password and Confirm Password do not match.');
      return;
    }

    setResettingPassword(true);
    try {
      const result = await resetPassword({
        resetToken,
        newPassword,
      });
      setResetToken('');
      setNewPassword('');
      setConfirmPassword('');
      navigate('/login', {
        replace: true,
        state: {
          successMessage:
            result.message || 'Password reset successful. Please sign in with your new password.',
        },
      });
    } catch (err) {
      setError(err.message || 'Unable to reset password.');
    } finally {
      setResettingPassword(false);
    }
  };

  const handleResendOtp = async () => {
    if (resendingOtp || cooldown > 0) return;
    setError('');
    setResendingOtp(true);
    try {
      if (!challengeId) {
        await handleSubmit({ preventDefault: () => {} });
        return;
      }

      const result = await sendOtp({ challengeId, purpose: 'password_reset' });
      const resolvedMode = result.otp_mode || activeOtpMode;
      let nextExpiresIn = result.expires_in_seconds ?? 300;
      let nextCooldown = result.resend_cooldown_seconds ?? 60;
      const nextChallengeId = result.challenge_id || challengeId;

      if (resolvedMode === 'msg91_widget') {
        let retryResult;
        try {
          retryResult = await retryWidgetOtp({
            widgetId: otpConfig.widget_id,
            tokenAuth: otpConfig.widget_token_auth,
            captchaRenderId: FORGOT_CAPTCHA_ID,
            reqId: widgetReqId,
            mobileNumber: verifiedMobile,
          });
        } catch (sdkErr) {
          await reportOtpDispatchFailed({
            challengeId: nextChallengeId,
            purpose: 'password_reset',
          }).catch(() => {});
          setCooldown(0);
          throw sdkErr;
        }

        const confirmed = await confirmOtpDispatched({
          challengeId: nextChallengeId,
          purpose: 'password_reset',
          widgetReqId: retryResult.reqId,
        }).catch(() => null);

        nextExpiresIn = confirmed?.expires_in_seconds ?? nextExpiresIn;
        nextCooldown = confirmed?.resend_cooldown_seconds ?? nextCooldown;
        if (retryResult.reqId) {
          setWidgetReqId(retryResult.reqId);
        }
      }

      setChallengeId(nextChallengeId);
      setActiveOtpMode(resolvedMode);
      setVerifiedWidgetAuth(null);
      setExpiresIn(nextExpiresIn);
      setCooldown(nextCooldown);
      setStatusMessage(result.message || 'A new verification code has been dispatched.');
    } catch (err) {
      setError(err.message || 'Unable to resend OTP right now.');
    } finally {
      setResendingOtp(false);
    }
  };

  return (
    <div className="auth-container">
      <AuroraWaveBackdrop variant="auth" />
      <div className="auth-card" style={{ borderTopColor: 'var(--electric-blue)' }}>
        <span className="badge badge-info" style={{ marginBottom: '0.65rem' }}>
          <KeyRound size={14} />
          <span>Account Recovery</span>
        </span>
        <h1 style={{ fontSize: '1.55rem', marginBottom: '0.35rem' }}>Forgot Password</h1>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem', marginBottom: '1.25rem' }}>
          Enter your registered email address to receive a recovery OTP on your verified mobile number.
        </p>

        {statusMessage && (
          <div role="status" className="alert-banner alert-info">
            {statusMessage}
          </div>
        )}

        {error && (
          <div role="alert" className="alert-banner alert-error">
            {error}
          </div>
        )}

        {!resetToken && (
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
              {submitting ? 'Sending Recovery OTP...' : otpStepOpen ? 'Request New OTP' : 'Send Recovery OTP'}
            </button>
          </form>
        )}

        {otpStepOpen && !resetToken && (
          <section
            aria-label="Verify Recovery OTP"
            style={{
              marginTop: '1.25rem',
              paddingTop: '1.15rem',
              borderTop: '1px solid var(--border-color)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', marginBottom: '0.65rem' }}>
              <ShieldCheck size={16} color="var(--purple-600)" />
              <h2 style={{ fontSize: '1.05rem', margin: 0 }}>Enter Recovery OTP</h2>
            </div>

            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                fontSize: '0.84rem',
                color: 'var(--text-secondary)',
                marginBottom: '0.85rem',
                padding: '0.6rem 0.85rem',
                background: 'var(--ice-white)',
                border: '1px solid var(--border-color)',
                borderRadius: 'var(--radius-sm)',
              }}
            >
              <span>Expires in: <strong>{formatCountdown(expiresIn)}</strong></span>
              <span>Resend in: <strong>{cooldown > 0 ? `${cooldown}s` : 'Ready'}</strong></span>
            </div>

            <form onSubmit={handleVerifyOtp}>
              <div className="form-group">
                <label className="form-label" htmlFor="fp-otp-code">6-Digit OTP</label>
                <input
                  id="fp-otp-code"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  className="form-input"
                  placeholder="Enter 6-digit OTP"
                  value={otp}
                  onChange={(e) => setOtp(e.target.value.replace(/\D/g, '').slice(0, 6))}
                  style={{ letterSpacing: '0.25em', fontWeight: 700, fontSize: '1.05rem' }}
                  required
                />
              </div>

              <button
                type="submit"
                className="btn btn-primary"
                style={{ width: '100%', marginBottom: '0.65rem' }}
                disabled={verifyingOtp || expiresIn === 0}
              >
                {verifyingOtp ? 'Verifying OTP...' : 'Verify OTP & Continue'}
              </button>

              <button
                type="button"
                className="btn btn-secondary"
                style={{ width: '100%' }}
                onClick={handleResendOtp}
                disabled={resendingOtp || cooldown > 0}
              >
                {resendingOtp
                  ? 'Resending...'
                  : cooldown > 0
                    ? `Resend OTP (${cooldown}s)`
                    : 'Resend OTP'}
              </button>
            </form>

            {!challengeId && (
              <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: '0.75rem', marginBottom: 0 }}>
                Haven&apos;t registered yet?{' '}
                <Link to="/register" style={{ color: 'var(--purple-600)', fontWeight: 600 }}>
                  Create an account
                </Link>
              </p>
            )}
          </section>
        )}

        {resetToken && (
          <section
            aria-label="Set New Password"
            style={{
              marginTop: '0.5rem',
              paddingTop: '1.15rem',
              borderTop: '1px solid var(--border-color)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', marginBottom: '0.4rem' }}>
              <LockKeyhole size={16} color="var(--purple-600)" />
              <h2 style={{ fontSize: '1.1rem', margin: 0 }}>Set New Password</h2>
            </div>
            <p style={{ color: 'var(--text-secondary)', fontSize: '0.86rem', marginBottom: '1rem' }}>
              Choose a strong password of at least 12 characters. All previous sessions will be signed out.
            </p>

            <form onSubmit={handleResetPassword}>
              <div className="form-group">
                <label className="form-label" htmlFor="fp-rp-new">New Password (12+ chars)</label>
                <div style={{ position: 'relative' }}>
                  <input
                    id="fp-rp-new"
                    type={showPassword ? 'text' : 'password'}
                    className="form-input"
                    placeholder="Min 12 characters"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    autoComplete="new-password"
                    style={{ paddingRight: '2.5rem' }}
                    required
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    style={{
                      position: 'absolute',
                      right: '0.65rem',
                      top: '50%',
                      transform: 'translateY(-50%)',
                      background: 'none',
                      border: 'none',
                      color: 'var(--text-muted)',
                      cursor: 'pointer',
                    }}
                  >
                    {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </div>
              </div>

              <div className="form-group">
                <label className="form-label" htmlFor="fp-rp-confirm">Confirm New Password</label>
                <input
                  id="fp-rp-confirm"
                  type={showPassword ? 'text' : 'password'}
                  className="form-input"
                  placeholder="Confirm new password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  autoComplete="new-password"
                  required
                />
              </div>

              <button type="submit" className="btn btn-primary" style={{ width: '100%' }} disabled={resettingPassword}>
                {resettingPassword ? 'Updating Password...' : 'Reset Password'}
              </button>
            </form>
          </section>
        )}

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
