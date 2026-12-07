import { Outlet, useLocation } from 'react-router-dom';
import Navbar from './Navbar';
import Footer from './Footer';

export default function PublicLayout() {
  const location = useLocation();

  return (
    <div className="public-shell">
      <Navbar showMenuButton={false} />
      <main className="public-main">
        <div key={location.pathname} className="page-transition-wrap">
          <Outlet />
        </div>
      </main>
      <Footer />
    </div>
  );
}
