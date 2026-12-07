import { Link, useNavigate } from 'react-router-dom';
import { LogOut, Menu, PanelLeft, PanelLeftClose, PanelLeftOpen, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import AccountDropdown from './AccountDropdown';
import { BrandLogoMark } from './MidnightAuroraAssets';

export default function Navbar({
  showMenuButton = false,
  isSidebarOpen = false,
  sidebarMode = 'expanded',
  onToggleMobileDrawer,
  onToggleSidebar,
}) {
  const { isAuthenticated, user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  const DesktopToggleIcon =
    sidebarMode === 'hidden'
      ? PanelLeftOpen
      : sidebarMode === 'collapsed'
        ? PanelLeft
        : PanelLeftClose;

  return (
    <header className="navbar">
      <div className="navbar-left">
        {showMenuButton && (
          <>
            <button
              type="button"
              className="menu-toggle"
              onClick={onToggleMobileDrawer || onToggleSidebar}
              aria-expanded={isSidebarOpen}
              aria-label={isSidebarOpen ? 'Close navigation menu' : 'Open navigation menu'}
            >
              {isSidebarOpen ? <X size={20} /> : <Menu size={20} />}
            </button>
            <button
              type="button"
              className="sidebar-toggle-btn"
              onClick={onToggleSidebar}
              aria-expanded={sidebarMode !== 'hidden'}
              aria-label={
                sidebarMode === 'hidden'
                  ? 'Show sidebar'
                  : sidebarMode === 'collapsed'
                    ? 'Hide sidebar'
                    : 'Collapse sidebar'
              }
              title={`Sidebar: ${sidebarMode} (click to cycle)`}
            >
              <DesktopToggleIcon size={18} />
            </button>
          </>
        )}
        <Link to="/" className="brand">
          <BrandLogoMark />
          <span>VidyaMitra</span>
        </Link>
      </div>

      <nav className="navbar-actions" aria-label="Top navigation">
        {isAuthenticated ? (
          <>
            <Link to="/dashboard" className="nav-pill">
              Dashboard
            </Link>
            <AccountDropdown user={user} onLogout={handleLogout} />
            <button
              type="button"
              onClick={handleLogout}
              className="nav-pill nav-pill-primary"
              style={{ cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}
            >
              <LogOut size={14} />
              <span>Logout</span>
            </button>
          </>
        ) : (
          <>
            <Link to="/login" className="nav-pill">
              Login
            </Link>
            <Link to="/register" className="nav-pill nav-pill-primary">
              Get Started
            </Link>
          </>
        )}
      </nav>
    </header>
  );
}
