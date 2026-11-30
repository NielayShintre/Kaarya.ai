import { BrowserRouter, NavLink, Route, Routes, Navigate } from 'react-router-dom';
import { BRAND_CONFIG } from './config/brand';
import { CustomerBookPage } from './pages/CustomerBookPage';
import { OwnerDashboardPage } from './pages/OwnerDashboardPage';
import { PublicBookingPage } from './pages/PublicBookingPage';
import { WelcomePage } from './pages/WelcomePage';

export function App() {
  return (
    <BrowserRouter>
      <div className="kaarya-paper-bg min-h-screen text-[#272824]">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-xl focus:bg-[#272824] focus:px-4 focus:py-2 focus:text-xs focus:font-semibold focus:text-[#F8F6F1]"
        >
          Skip to main content
        </a>
        <header className="sticky top-0 z-20 border-b border-[#DDD4C6] bg-[#F8F6F1]/95 backdrop-blur-xs">
          <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
            <NavLink to="/" className="flex items-center gap-3">
              <img
                src={BRAND_CONFIG.logoPath}
                alt={`${BRAND_CONFIG.name} mark`}
                className="h-9 w-9 rounded-xl"
              />
              <div className="leading-tight">
                <span className="block text-base font-bold tracking-tight text-[#272824]">
                  {BRAND_CONFIG.name}
                </span>
                <span className="hidden text-xs text-[#5F5E57] sm:block">
                  {BRAND_CONFIG.demoBusiness.name} · {BRAND_CONFIG.demoBusiness.city}
                </span>
              </div>
            </NavLink>

            <nav
              aria-label="Primary"
              className="flex items-center gap-1 rounded-xl border border-[#DDD4C6] bg-[#EAE1D4]/55 p-1 text-xs font-semibold"
            >
              <NavLink
                to="/"
                end
                className={({ isActive }) =>
                  `hidden rounded-lg px-3 py-1.5 transition sm:inline-block ${
                    isActive
                      ? 'bg-[#272824] text-[#F8F6F1]'
                      : 'text-[#5F5E57] hover:text-[#272824]'
                  }`
                }
              >
                Overview
              </NavLink>
              <NavLink
                to="/book"
                className={({ isActive }) =>
                  `rounded-lg px-3 py-1.5 transition ${
                    isActive
                      ? 'bg-[#272824] text-[#F8F6F1]'
                      : 'text-[#5F5E57] hover:text-[#272824]'
                  }`
                }
              >
                Customer Desk
              </NavLink>
              <NavLink
                to="/dashboard"
                className={({ isActive }) =>
                  `rounded-lg px-3 py-1.5 transition ${
                    isActive
                      ? 'bg-[#272824] text-[#F8F6F1]'
                      : 'text-[#5F5E57] hover:text-[#272824]'
                  }`
                }
              >
                Owner Desk
              </NavLink>
            </nav>
          </div>
        </header>

        <div id="main-content">
          <Routes>
            <Route path="/" element={<WelcomePage />} />
            <Route path="/book" element={<CustomerBookPage />} />
            <Route path="/booking/:token" element={<PublicBookingPage />} />
            <Route path="/dashboard" element={<OwnerDashboardPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </div>
      </div>
    </BrowserRouter>
  );
}

export default App;
