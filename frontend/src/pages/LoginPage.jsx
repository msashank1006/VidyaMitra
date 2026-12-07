import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Eye, EyeOff, Lock, Sparkles } from 'lucide-react';
import { AuroraWaveBackdrop, CareerJourneyBannerIllustration } from '../components/MidnightAuroraAssets';
import { useAuth } from '../context/AuthContext';

export default function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { login } = useAuth();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const successBanner = location.state?.successMessage || '';
  const redirectTo = location.state?.from || '/dashboard';

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;
    setError('');

    if (!email.trim() || !password) {
      setError('Please enter both your email address and password.');
      return;
    }

    setSubmitting(true);
    try {
      await login({ email: email.trim(), password });
      navigate(redirectTo, { replace: true });
    } catch (err) {
      setError(err.message || 'Unable to sign in. Please check your credentials.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-container">
      <AuroraWaveBackdrop variant="auth" />
      <div className="auth-split-wrapper">
        <div className="auth-split-visual">
          <AuroraWaveBackdrop variant="banner" />
          <div style={{ position: 'relative', zIndex: 2 }}>
            <span className="welcome-kicker">
              <Sparkles size={13} />
              <span>Midnight Aurora Workspace</span>
            </span>
            <h2 style={{ color: '#ffffff', fontSize: '1.65rem', marginBottom: '0.65rem' }}>
              Continue Your Career Journey
            </h2>
            <p style={{ color: 'var(--soft-lavender)', fontSize: '0.9rem', margin: 0 }}>
              Access your AI resume reports, skill gap analytics, mock interviews, and personalized learning roadmap.
            </p>
          </div>
          <CareerJourneyBannerIllustration />
        </div>

        <div className="auth-split-form">
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem', color: 'var(--royal-indigo)', fontSize: '0.8rem', fontWeight: 700, marginBottom: '0.45rem' }}>
            <Lock size={14} />
            <span>Secure Student Sign In</span>
          </div>
          <h1 style={{ fontSize: '1.55rem', marginBottom: '0.35rem' }}>Welcome Back</h1>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem', marginBottom: '1.25rem' }}>
            Sign in to your VidyaMitra student account.
          </p>

          {successBanner && (
            <div role="status" className="alert-banner alert-success">
              {successBanner}
            </div>
          )}

          {error && (
            <div role="alert" className="alert-banner alert-error">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit}>
            <div className="form-group">
              <label className="form-label" htmlFor="login-email">Email Address</label>
              <input
                id="login-email"
                type="email"
                className="form-input"
                placeholder="student@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
                required
              />
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="login-password">Password</label>
              <div style={{ position: 'relative' }}>
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  className="form-input"
                  placeholder="Enter your password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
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
                    padding: '0.2rem',
                  }}
                >
                  {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: '1rem' }}>
              <Link to="/forgot-password" style={{ fontSize: '0.86rem', color: 'var(--vibrant-violet)', fontWeight: 600 }}>
                Forgot password?
              </Link>
            </div>

            <button type="submit" className="btn btn-primary" style={{ width: '100%' }} disabled={submitting}>
              {submitting ? 'Signing In...' : 'Sign In'}
            </button>
          </form>

          <p style={{ textAlign: 'center', fontSize: '0.88rem', color: 'var(--text-secondary)', marginTop: '1.25rem', marginBottom: 0 }}>
            Don&apos;t have an account?{' '}
            <Link to="/register" style={{ color: 'var(--vibrant-violet)', fontWeight: 600 }}>
              Register
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
