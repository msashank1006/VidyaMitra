import { useNavigate } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import { useAuth } from '../context/AuthContext';

export default function SettingsPage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  return (
    <div>
      <PageHeader
        title="Settings"
        subtitle="Manage account preferences, security options, and active session."
      />

      <div className="grid-2">
        <div className="card card-pastel-lavender">
          <h2 className="card-title">Account Security</h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem' }}>
            Signed in as <strong>{user?.email}</strong> ({user?.mobile_masked}).
          </p>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => navigate('/forgot-password')}
          >
            Reset Password via Mobile OTP
          </button>
        </div>

        <div className="card card-pastel-ice">
          <h2 className="card-title">Session</h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem' }}>
            Sign out of your current VidyaMitra session and revoke your refresh token.
          </p>
          <button type="button" className="btn btn-navy" onClick={handleLogout}>
            Logout
          </button>
        </div>
      </div>
    </div>
  );
}
