import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import ModuleNotice from '../components/ModuleNotice';

export default function OtpVerificationPage() {
  const navigate = useNavigate();
  const [otp, setOtp] = useState('');

  const handleSubmit = (e) => {
    e.preventDefault();
    navigate('/login');
  };

  return (
    <div className="auth-container">
      <div className="auth-card">
        <h1 style={{ fontSize: '1.5rem', marginBottom: '0.35rem' }}>Mobile SMS OTP Verification</h1>
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem', marginBottom: '1.25rem' }}>
          Enter the 6-digit verification code sent to your registered mobile number.
        </p>

        <ModuleNotice message="OTP generation, 5-minute expiry, and rate limiting will be wired in Phase 7." />

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label className="form-label" htmlFor="otp-code">6-Digit OTP</label>
            <input
              id="otp-code"
              type="text"
              inputMode="numeric"
              maxLength={6}
              className="form-input"
              placeholder="Enter 6-digit code"
              value={otp}
              onChange={(e) => setOtp(e.target.value)}
              required
            />
          </div>

          <button type="submit" className="btn btn-primary" style={{ width: '100%', marginBottom: '0.75rem' }}>
            Verify OTP (Preview)
          </button>

          <button type="button" className="btn btn-secondary" style={{ width: '100%' }}>
            Resend OTP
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
