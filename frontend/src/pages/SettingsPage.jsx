import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Camera, KeyRound, LogOut, Shield, UserCheck } from 'lucide-react';
import AuroraPageHeader from '../components/AuroraPageHeader';
import { AvatarUploadModal, ProfileAvatar } from '../components/ProfileAvatar';
import { useAuth } from '../context/AuthContext';

export default function SettingsPage() {
  const { user, logout, updateUserAvatar } = useAuth();
  const navigate = useNavigate();
  const [avatarModalOpen, setAvatarModalOpen] = useState(false);

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  return (
    <div>
      <AuroraPageHeader
        title="Account & Security Settings"
        subtitle="Manage your student identity, profile picture, security recovery options, privacy preferences, and active session."
        badge="Settings"
        theme="indigo"
        illustration="settings"
      />

      <div className="grid-2" style={{ marginBottom: '1.25rem' }}>
        <div className="card card-pastel-sky card-interactive">
          <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <UserCheck size={18} color="var(--electric-blue)" />
            <span>Account Information</span>
          </h2>
          <div style={{ fontSize: '0.9rem', display: 'flex', flexDirection: 'column', gap: '0.35rem', color: 'var(--text-secondary)' }}>
            <div><strong>Full Name:</strong> {user?.full_name || 'Student'}</div>
            <div><strong>Email:</strong> {user?.email || '—'}</div>
            <div><strong>Verified Mobile:</strong> {user?.mobile_masked || '—'}</div>
            <div><strong>Status:</strong> <span className="badge badge-info">{user?.account_status || 'active'}</span></div>
          </div>
        </div>

        <div className="card card-pastel-lavender card-interactive">
          <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Camera size={18} color="var(--vibrant-violet)" />
            <span>Profile Picture Management</span>
          </h2>
          <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
            <ProfileAvatar name={user?.full_name} avatarUrl={user?.avatar_url} size={64} />
            <div>
              <p style={{ margin: '0 0 0.65rem', fontSize: '0.86rem', color: 'var(--text-secondary)' }}>
                Upload a JPEG, PNG, or WebP portrait (max 5 MB). EXIF metadata is removed automatically.
              </p>
              <button type="button" className="btn btn-primary" onClick={() => setAvatarModalOpen(true)}>
                <Camera size={15} />
                <span>Manage Photo</span>
              </button>
            </div>
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card card-pastel-mint card-interactive">
          <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <KeyRound size={18} color="var(--success)" />
            <span>Password &amp; Security</span>
          </h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>
            Signed in with HttpOnly JWT authentication and CSRF protection. Reset your password anytime via verified SMS OTP.
          </p>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => navigate('/forgot-password')}
          >
            Reset Password via Mobile OTP
          </button>
        </div>

        <div className="card card-pastel-ice card-interactive">
          <h2 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Shield size={18} color="var(--royal-indigo)" />
            <span>Privacy &amp; Active Session</span>
          </h2>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>
            Interview webcam processing stays local in your browser, temporary answer audio is deleted after transcription, and all student data can be removed individually.
          </p>
          <button type="button" className="btn btn-navy" onClick={handleLogout}>
            <LogOut size={15} />
            <span>Logout</span>
          </button>
        </div>
      </div>

      <AvatarUploadModal
        isOpen={avatarModalOpen}
        onClose={() => setAvatarModalOpen(false)}
        currentAvatarUrl={user?.avatar_url}
        name={user?.full_name}
        onAvatarUpdated={(updatedProfile) => {
          updateUserAvatar(updatedProfile?.avatar_url || '');
        }}
      />
    </div>
  );
}
