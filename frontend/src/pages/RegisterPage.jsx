import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Eye, EyeOff } from 'lucide-react';
import { registerUser } from '../services/api';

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
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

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
    if (formData.password.length < 12) {
      setError('Password must be at least 12 characters long.');
      return;
    }
    if (formData.password !== formData.confirmPassword) {
      setError('Password and Confirm Password do not match.');
      return;
    }

    const fullMobile = `${formData.countryCode}${formData.mobileLocal.replace(/\s+/g, '')}`;

    setSubmitting(true);
    try {
      const result = await registerUser({
        fullName: formData.fullName.trim(),
        email: formData.email.trim(),
        mobileNumber: fullMobile,
        password: formData.password,
      });

      navigate('/verify-otp', {
        state: {
          challengeId: result.challenge_id,
          purpose: 'registration',
          expiresInSeconds: result.expires_in_seconds,
          resendCooldownSeconds: result.resend_cooldown_seconds,
          maskedMobile: result.masked_mobile,
        },
      });
    } catch (err) {
      setError(err.message || 'Registration failed. Please verify your details.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-container">
      <div className="auth-card" style={{ maxWidth: '500px' }}>
        <h1 style={{ fontSize: '1.5rem', marginBottom: '0.35rem' }}>Create Your Account</h1>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem', marginBottom: '1.25rem' }}>
          Register to access resume evaluation, skill gap analysis, and career planning.
        </p>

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
  );
}
