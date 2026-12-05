import { Link, useNavigate } from 'react-router-dom';
import { Menu, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function Navbar({ showMenuButton = false, isSidebarOpen = false, onToggleSidebar }) {
  const { isAuthenticated, user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  return (
    <header className="navbar">
      <div className="navbar-left">
        {showMenuButton && (
          <button
            type="button"
            className="menu-toggle"
            onClick={onToggleSidebar}
            aria-label={isSidebarOpen ? 'Close navigation menu' : 'Open navigation menu'}
          >
            {isSidebarOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
        )}
        <Link to="/" className="brand">
          <span className="brand-badge">VM</span>
          <span>VidyaMitra</span>
        </Link>
      </div>

      <nav className="navbar-actions" aria-label="Top navigation">
        {isAuthenticated ? (
          <>
            <Link to="/dashboard" className="nav-pill">
              Dashboard
            </Link>
            <span className="nav-pill" style={{ opacity: 0.85, cursor: 'default' }}>
              {user?.full_name}
            </span>
            <button
              type="button"
              onClick={handleLogout}
              className="nav-pill nav-pill-primary"
              style={{ border: 'none', cursor: 'pointer' }}
            >
              Logout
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
