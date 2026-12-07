import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Eye, EyeOff, LockKeyhole } from 'lucide-react';
import { AuroraWaveBackdrop } from '../components/MidnightAuroraAssets';
import { resetPassword } from '../services/api';

export default function ResetPasswordPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const resetToken = location.state?.resetToken || '';

  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;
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

    setSubmitting(true);
    try {
      const result = await resetPassword({
        resetToken,
        newPassword,
      });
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
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-container">
      <AuroraWaveBackdrop variant="auth" />
      <div className="auth-card" style={{ borderTopColor: 'var(--electric-blue)' }}>
        <span className="badge badge-info" style={{ marginBottom: '0.65rem' }}>
          <LockKeyhole size={14} />
          <span>Reset Credentials</span>
        </span>
        <h1 style={{ fontSize: '1.55rem', marginBottom: '0.35rem' }}>Set New Password</h1>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem', marginBottom: '1.25rem' }}>
          Choose a strong password of at least 12 characters. All previous sessions will be signed out.
        </p>

        {error && (
          <div role="alert" className="alert-banner alert-error">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label className="form-label" htmlFor="rp-new">New Password (12+ chars)</label>
            <div style={{ position: 'relative' }}>
              <input
                id="rp-new"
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
            <label className="form-label" htmlFor="rp-confirm">Confirm New Password</label>
            <input
              id="rp-confirm"
              type={showPassword ? 'text' : 'password'}
              className="form-input"
              placeholder="Confirm new password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              autoComplete="new-password"
              required
            />
          </div>

          <button type="submit" className="btn btn-primary" style={{ width: '100%' }} disabled={submitting}>
            {submitting ? 'Updating Password...' : 'Reset Password'}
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
