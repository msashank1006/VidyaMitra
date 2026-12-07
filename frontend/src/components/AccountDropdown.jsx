import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ChevronDown, LogOut, Pencil, Settings, User } from 'lucide-react';
import { ProfileAvatar } from './ProfileAvatar';

export default function AccountDropdown({ user, onLogout }) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef(null);
  const navigate = useNavigate();

  useEffect(() => {
    const onDocClick = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    const onKey = (e) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDocClick);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      document.removeEventListener('keydown', onKey);
    };
  }, []);

  const go = (path) => {
    setOpen(false);
    navigate(path);
  };

  return (
    <div ref={wrapRef} className="account-dropdown-wrap">
      <button
        type="button"
        className="account-trigger"
        onClick={() => setOpen((p) => !p)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label="Account menu"
      >
        <ProfileAvatar name={user?.full_name} avatarUrl={user?.avatar_url} size={30} border={false} />
        <span className="account-trigger-name">{user?.full_name}</span>
        <ChevronDown size={15} className={`account-chevron ${open ? 'open' : ''}`} />
      </button>

      {open && (
        <div role="menu" className="account-menu">
          <div className="account-menu-header">
            <div style={{ fontWeight: 700, fontSize: '0.88rem', color: 'var(--midnight-navy)' }}>{user?.full_name}</div>
            <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>{user?.email}</div>
          </div>
          <button type="button" role="menuitem" className="account-menu-item" onClick={() => go('/profile')}>
            <User size={15} />
            <span>View Profile</span>
          </button>
          <button type="button" role="menuitem" className="account-menu-item" onClick={() => go('/profile?edit=1')}>
            <Pencil size={15} />
            <span>Edit Profile</span>
          </button>
          <button type="button" role="menuitem" className="account-menu-item" onClick={() => go('/settings')}>
            <Settings size={15} />
            <span>Settings</span>
          </button>
          <div className="account-menu-divider" />
          <button
            type="button"
            role="menuitem"
            className="account-menu-item account-menu-danger"
            onClick={() => {
              setOpen(false);
              onLogout?.();
            }}
          >
            <LogOut size={15} />
            <span>Logout</span>
          </button>
        </div>
      )}
    </div>
  );
}
