import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Eye, EyeOff, UserPlus } from 'lucide-react';
import { AuroraWaveBackdrop } from '../components/MidnightAuroraAssets';
import {
  confirmOtpDispatched,
  getOtpConfig,
  registerUser,
  reportOtpDispatchFailed,
} from '../services/api';
import {
  ensureMsg91WidgetReady,
  getWidgetCaptchaState,
  sendWidgetOtp,
} from '../services/msg91Widget';

const REGISTER_CAPTCHA_ID = 'msg91-register-captcha';

export default function RegisterPage() {
  const navigate = useNavigate();
  const [formData, setFormData] = useState({
    fullName: '',
    email: '',
    countryCode: '+91',
    mobileLocal: '',
    password: '',
    confirmPassword: '',
  });
  const [otpConfig, setOtpConfig] = useState({
    otp_mode: 'test_local',
    widget_id: '',
    widget_token_auth: '',
  });
  const [widgetStatus, setWidgetStatus] = useState('idle');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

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
      captchaRenderId: REGISTER_CAPTCHA_ID,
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

  const handleChange = (e) => {
    setFormData((prev) => ({ ...prev, [e.target.name]: e.target.value }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;
    setError('');

    if (formData.fullName.trim().length < 2) {
      setError('Full name must be at least 2 characters.');
      return;
    }
    const cleanLocalMobile = formData.mobileLocal.replace(/[\s-]+/g, '');
    if (!/^\d{7,15}$/.test(cleanLocalMobile)) {
      setError('Please enter a valid numeric mobile number.');
      return;
    }
    if (formData.password.length < 12) {
      setError('Password must be at least 12 characters long.');
      return;
    }
    if (formData.password !== formData.confirmPassword) {
      setError('Password and Confirm Password do not match.');
      return;
    }

    const fullMobile = `${formData.countryCode}${cleanLocalMobile}`;

    setSubmitting(true);
    try {
      let activeConfig = otpConfig;
      if (isWidgetMode) {
        await ensureMsg91WidgetReady({
          widgetId: activeConfig.widget_id,
          tokenAuth: activeConfig.widget_token_auth,
          captchaRenderId: REGISTER_CAPTCHA_ID,
        });
        const captchaState = getWidgetCaptchaState();
        if (captchaState.visible && !captchaState.verified) {
          setError('Please complete the CAPTCHA verification above before requesting an OTP.');
          setSubmitting(false);
          return;
        }
      }

      const result = await registerUser({
        fullName: formData.fullName.trim(),
        email: formData.email.trim(),
        mobileNumber: fullMobile,
        password: formData.password,
      });

      const navState = {
        challengeId: result.challenge_id,
        purpose: 'registration',
        expiresInSeconds: result.expires_in_seconds,
        resendCooldownSeconds: result.resend_cooldown_seconds,
        maskedMobile: result.masked_mobile,
        otpMode: result.otp_mode || 'test_local',
      };

      if (result.otp_mode === 'msg91_widget') {
        if (!activeConfig.widget_id || !activeConfig.widget_token_auth) {
          activeConfig = (await getOtpConfig().catch(() => null)) || activeConfig;
        }
        const widgetId = activeConfig?.widget_id || '';
        const widgetTokenAuth = activeConfig?.widget_token_auth || '';
        let widgetResult;
        try {
          widgetResult = await sendWidgetOtp({
            widgetId,
            tokenAuth: widgetTokenAuth,
            captchaRenderId: REGISTER_CAPTCHA_ID,
            mobileNumber: fullMobile,
          });
        } catch (sdkErr) {
          await reportOtpDispatchFailed({
            challengeId: result.challenge_id,
            purpose: 'registration',
          }).catch(() => {});
          throw sdkErr;
        }

        const confirmed = await confirmOtpDispatched({
          challengeId: result.challenge_id,
          purpose: 'registration',
          widgetReqId: widgetResult.reqId,
        }).catch(() => null);

        navState.expiresInSeconds = confirmed?.expires_in_seconds ?? navState.expiresInSeconds;
        navState.resendCooldownSeconds =
          confirmed?.resend_cooldown_seconds ?? navState.resendCooldownSeconds;
        navState.widgetReqId = widgetResult.reqId;
        navState.widgetId = widgetId;
        navState.widgetTokenAuth = widgetTokenAuth;
        navState.mobileNumber = fullMobile;
      }

      navigate('/verify-otp', { state: navState });
    } catch (err) {
      setError(err.message || 'Registration failed. Please verify your details.');
    } finally {
      setSubmitting(false);
    }
  };

  const getPasswordStrength = (pw) => {
    if (!pw) return { label: '', pct: 0, color: 'var(--border-color)' };
    let score = 0;
    if (pw.length >= 12) score += 40;
    else if (pw.length >= 8) score += 20;
    if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) score += 20;
    if (/\d/.test(pw)) score += 20;
    if (/[^A-Za-z0-9]/.test(pw)) score += 20;
    if (score >= 80) return { label: 'Strong', pct: 100, color: 'var(--emerald-green)' };
    if (score >= 50) return { label: 'Good', pct: 65, color: 'var(--neon-cyan)' };
    return { label: 'Needs 12+ chars', pct: 32, color: 'var(--coral-orange)' };
  };
  const strength = getPasswordStrength(formData.password);

  return (
    <div className="auth-container">
      <AuroraWaveBackdrop variant="auth" />
      <div className="auth-card" style={{ maxWidth: '540px', padding: 0, overflow: 'hidden' }}>
        <div style={{ background: 'linear-gradient(125deg, var(--royal-indigo), var(--electric-purple), #155E75)', padding: '1.35rem 1.85rem', color: '#ffffff' }}>
          <span className="welcome-kicker" style={{ marginBottom: '0.45rem' }}>
            <UserPlus size={13} />
            <span>Student Onboarding</span>
          </span>
          <h1 style={{ fontSize: '1.55rem', color: '#ffffff', marginBottom: '0.25rem' }}>Create Your Account</h1>
          <p style={{ color: 'var(--soft-lavender)', fontSize: '0.88rem', margin: 0 }}>
            Register to unlock resume evaluation, skill gap analysis, and AI mock interviews.
          </p>
        </div>

        <div style={{ padding: '1.75rem 1.85rem' }}>

        {error && (
          <div role="alert" className="alert-banner alert-error">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label className="form-label" htmlFor="reg-name">Full Name</label>
            <input
              id="reg-name"
              name="fullName"
              type="text"
              className="form-input"
              placeholder="Enter your full name"
              value={formData.fullName}
              onChange={handleChange}
              autoComplete="name"
              required
            />
          </div>

          <div className="form-group">
            <label className="form-label" htmlFor="reg-email">Email Address</label>
            <input
              id="reg-email"
              name="email"
              type="email"
              className="form-input"
              placeholder="student@example.com"
              value={formData.email}
              onChange={handleChange}
              autoComplete="email"
              required
            />
          </div>

          <div className="form-group">
            <label className="form-label" htmlFor="reg-mobile">Mobile Number</label>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <select
                aria-label="Country code"
                name="countryCode"
                className="form-select"
                style={{ width: '110px', flexShrink: 0 }}
                value={formData.countryCode}
                onChange={handleChange}
              >
                <option value="+91">+91 (IN)</option>
                <option value="+1">+1 (US)</option>
                <option value="+44">+44 (UK)</option>
              </select>
              <input
                id="reg-mobile"
                name="mobileLocal"
                type="tel"
                className="form-input"
                placeholder="9876543210"
                value={formData.mobileLocal}
                onChange={handleChange}
                autoComplete="tel-national"
                required
              />
            </div>
          </div>

          <div className="grid-2">
            <div className="form-group">
              <label className="form-label" htmlFor="reg-pass">Password (12+ chars)</label>
              <div style={{ position: 'relative' }}>
                <input
                  id="reg-pass"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  className="form-input"
                  placeholder="Min 12 characters"
                  value={formData.password}
                  onChange={handleChange}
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
                    right: '0.6rem',
                    top: '50%',
                    transform: 'translateY(-50%)',
                    background: 'none',
                    border: 'none',
                    color: 'var(--text-muted)',
                    cursor: 'pointer',
                  }}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="reg-confirm">Confirm Password</label>
              <input
                id="reg-confirm"
                name="confirmPassword"
                type={showPassword ? 'text' : 'password'}
                className="form-input"
                placeholder="Confirm password"
                value={formData.confirmPassword}
                onChange={handleChange}
                autoComplete="new-password"
                required
              />
            </div>
          </div>

          {formData.password && (
            <div style={{ marginBottom: '0.9rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.76rem', marginBottom: '0.25rem', color: 'var(--text-secondary)' }}>
                <span>Password Strength</span>
                <strong style={{ color: strength.color }}>{strength.label}</strong>
              </div>
              <div className="progress-track" style={{ height: '6px' }}>
                <div style={{ width: `${strength.pct}%`, height: '100%', background: strength.color, transition: 'width 200ms ease' }} />
              </div>
            </div>
          )}

          {isWidgetMode && (
            <div className="form-group">
              <div
                id={REGISTER_CAPTCHA_ID}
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
            {submitting ? 'Creating Account...' : 'Register & Send OTP'}
          </button>
        </form>

        <p style={{ textAlign: 'center', fontSize: '0.88rem', color: 'var(--text-secondary)', marginTop: '1.25rem', marginBottom: 0 }}>
          Already registered?{' '}
          <Link to="/login" style={{ color: 'var(--purple-600)', fontWeight: 600 }}>
            Login
          </Link>
        </p>
        </div>
      </div>
    </div>
  );
}
