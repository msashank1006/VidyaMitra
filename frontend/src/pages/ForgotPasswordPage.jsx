import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { forgotPassword } from '../services/api';

export default function ForgotPasswordPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [statusMessage, setStatusMessage] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;
    setError('');
    setStatusMessage('');

    if (!email.trim()) {
      setError('Please enter your registered email address.');
      return;
    }

    setSubmitting(true);
    try {
      const result = await forgotPassword({ email: email.trim() });
      if (result.challenge_id) {
        navigate('/verify-otp', {
          state: {
            challengeId: result.challenge_id,
            purpose: 'password_reset',
            expiresInSeconds: result.expires_in_seconds,
            resendCooldownSeconds: result.resend_cooldown_seconds,
          },
        });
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
