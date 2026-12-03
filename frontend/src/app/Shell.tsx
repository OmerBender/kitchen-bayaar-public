import { NavLink, Outlet, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/auth/AuthContext";
import { he } from "@/i18n/he";
import { Loading } from "@/components/ui";
import { Logo } from "@/components/Logo";

/** Route guard + chrome. Server-side authorization is the real gate; this only shapes the UI. */
export function Shell({ role }: { role: "CUSTOMER" | "SUPPLIER" }) {
  const { user, loading, logout } = useAuth();
  const loc = useLocation();
  const nav = useNavigate();
  const qc = useQueryClient();
  if (loading) return <Loading />;
  if (!user) return <Navigate to={role === "SUPPLIER" ? "/login/kitchen" : "/login/branch"} replace state={{ from: loc }} />;
  if (user.role !== role) return <Navigate to={user.role === "SUPPLIER" ? "/kitchen/dashboard" : "/branch/catalog"} replace />;

  const kitchen = role === "SUPPLIER";
  const doLogout = async () => {
    await logout();
    qc.clear();
    nav(kitchen ? "/login/kitchen" : "/login/branch", { replace: true });
  };

  return (
    <div className="shell">
      <header className="topbar topbar--brand">
        <div className="topbar__inner">
          <NavLink to={kitchen ? "/kitchen/dashboard" : "/branch/catalog"} className="brand" aria-label={he.appName}>
            <Logo className="brand__logo" />
            <span className="brand__role">{kitchen ? "Kitchen" : user.branch?.display_name}</span>
          </NavLink>
          <nav className="nav" aria-label="ניווט ראשי">
            {kitchen ? (
              <>
                <NavLink to="/kitchen/dashboard">{he.nav.dashboard}</NavLink>
                <NavLink to="/kitchen/products">{he.nav.products}</NavLink>
                <NavLink to="/kitchen/analytics">{he.nav.analytics}</NavLink>
                <NavLink to="/kitchen/users">{he.nav.users}</NavLink>
              </>
            ) : (
              <>
                <NavLink to="/branch/catalog">{he.nav.catalog}</NavLink>
                <NavLink to="/branch/orders">{he.nav.myOrders}</NavLink>
              </>
            )}
          </nav>
          <span className="topbar__user">{user.username}</span>
          <button type="button" className="topbar__logout" onClick={doLogout}>
            {he.nav.logout}
          </button>
        </div>
      </header>
      <main className="page">
        <Outlet />
      </main>
    </div>
  );
}
