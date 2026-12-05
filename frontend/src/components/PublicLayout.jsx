import { Outlet } from 'react-router-dom';
import Navbar from './Navbar';
import Footer from './Footer';

export default function PublicLayout() {
  return (
    <div className="public-shell">
      <Navbar showMenuButton={false} />
      <main className="public-main">
        <Outlet />
      </main>
      <Footer />
    </div>
  );
}
