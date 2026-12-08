import { useCallback, useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import Navbar from './Navbar';
import Sidebar from './Sidebar';
import Footer from './Footer';
import ApiStatusBanner from './ApiStatusBanner';
import { AuroraWaveBackdrop } from './MidnightAuroraAssets';

const SIDEBAR_STORAGE_KEY = 'vidyamitra_sidebar_mode';
const VALID_MODES = ['expanded', 'collapsed', 'hidden'];

function readStoredSidebarMode() {
  try {
    const saved = window.localStorage.getItem(SIDEBAR_STORAGE_KEY);
    if (saved && VALID_MODES.includes(saved)) {
      return saved;
    }
  } catch {
    // Ignore storage unavailability
  }
  return 'expanded';
}

export default function AppLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarMode, setSidebarMode] = useState(readStoredSidebarMode);
  const location = useLocation();

  const updateSidebarMode = useCallback((nextMode) => {
    if (!VALID_MODES.includes(nextMode)) return;
    setSidebarMode(nextMode);
    try {
      window.localStorage.setItem(SIDEBAR_STORAGE_KEY, nextMode);
    } catch {
      // Ignore storage errors
    }
  }, []);

  // Trigger smooth chart resize recalculation after sidebar width transition
  useEffect(() => {
    const timer = setTimeout(() => {
      window.dispatchEvent(new Event('resize'));
    }, 260);
    return () => clearTimeout(timer);
  }, [sidebarMode]);

  const handleNavbarToggle = () => {
    if (typeof window !== 'undefined' && window.innerWidth <= 960) {
      setSidebarOpen((prev) => !prev);
      return;
    }
    const next =
      sidebarMode === 'expanded'
        ? 'collapsed'
        : sidebarMode === 'collapsed'
          ? 'hidden'
          : 'expanded';
    updateSidebarMode(next);
  };

  const shellModifier =
    sidebarMode === 'collapsed'
      ? 'app-shell--collapsed'
      : sidebarMode === 'hidden'
        ? 'app-shell--hidden'
        : '';

  return (
    <div className={`app-shell ${shellModifier}`.trim()}>
      <div className="aurora-viewport-bg" aria-hidden="true">
        <AuroraWaveBackdrop variant="canvas" />
      </div>
      <Navbar
        showMenuButton
        isSidebarOpen={sidebarOpen}
        sidebarMode={sidebarMode}
        onToggleMobileDrawer={() => setSidebarOpen((prev) => !prev)}
        onToggleSidebar={handleNavbarToggle}
        onRestoreSidebar={() => updateSidebarMode('expanded')}
      />
      <div className="app-body">
        <Sidebar
          isOpen={sidebarOpen}
          mode={sidebarMode}
          onChangeMode={updateSidebarMode}
          onClose={() => setSidebarOpen(false)}
        />
        <div className="app-main">
          <main className="app-content">
            <ApiStatusBanner />
            <div key={location.pathname} className="page-transition-wrap">
              <Outlet />
            </div>
          </main>
          <Footer />
        </div>
      </div>
    </div>
  );
}
