import PageHeader from '../components/PageHeader';
import ModuleNotice from '../components/ModuleNotice';

export default function SettingsPage() {
  return (
    <div>
      <PageHeader
        title="Settings"
        subtitle="Manage account preferences, security options, and notification settings."
      />

      <ModuleNotice message="Account security actions (password update, logout, session management) will connect to FastAPI in Phase 7." />

      <div className="grid-2">
        <div className="card">
          <h2 className="card-title">Account Security</h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem' }}>
            Password changes and mobile OTP verification settings will be managed here.
          </p>
          <button type="button" className="btn btn-secondary">
            Change Password (Pending)
          </button>
        </div>

        <div className="card">
          <h2 className="card-title">Session</h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.92rem' }}>
            Sign out of your current VidyaMitra session safely.
          </p>
          <button type="button" className="btn btn-navy">
            Logout (Pending)
          </button>
        </div>
      </div>
    </div>
  );
}
