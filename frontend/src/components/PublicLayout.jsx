import { Outlet, useLocation } from 'react-router-dom';
import Navbar from './Navbar';
import Footer from './Footer';
import ApiStatusBanner from './ApiStatusBanner';
import { AuroraWaveBackdrop } from './MidnightAuroraAssets';

export default function PublicLayout() {
  const location = useLocation();

  return (
    <div className="public-shell">
      <div className="aurora-viewport-bg" aria-hidden="true">
        <AuroraWaveBackdrop variant="canvas" />
      </div>
      <Navbar showMenuButton={false} />
      <main className="public-main">
        <ApiStatusBanner />
        <div key={location.pathname} className="page-transition-wrap">
          <Outlet />
        </div>
      </main>
      <Footer />
    </div>
  );
}
