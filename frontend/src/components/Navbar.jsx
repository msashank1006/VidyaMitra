import { Link } from 'react-router-dom';
import { Menu, X } from 'lucide-react';

export default function Navbar({ showMenuButton = false, isSidebarOpen = false, onToggleSidebar }) {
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
        <Link to="/dashboard" className="nav-pill">
          Dashboard
        </Link>
        <Link to="/login" className="nav-pill">
          Login
        </Link>
        <Link to="/register" className="nav-pill nav-pill-primary">
          Get Started
        </Link>
      </nav>
    </header>
  );
}
