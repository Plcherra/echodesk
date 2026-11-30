import { NavLink, Outlet, useLocation } from "react-router-dom";
import { Brand } from "./ui";
import { useData } from "../lib/data";

const LINKS = [
  ["/dashboard", "Dashboard"],
  ["/receptionists", "Receptionists"],
  ["/calls", "Calls"],
  ["/plans", "Plans"],
  ["/settings", "Settings"],
] as const;

export function AppShell() {
  const { demo, profile } = useData();
  const { pathname } = useLocation();
  const prefix = demo ? "/demo" : "";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Brand to={`${prefix}/dashboard`} />
        <nav className="nav-links" aria-label="Main">
          {LINKS.map(([path, label]) => {
            const href = `${prefix}${path}`;
            const active = pathname === href || pathname.startsWith(`${href}/`);
            return (
              <NavLink key={path} to={href} className={active ? "active" : undefined}>
                {label}
              </NavLink>
            );
          })}
        </nav>
        <p className="sidebar-foot">
          {profile?.businessName || "Your business"}
          <br />
          {profile?.email}
        </p>
      </aside>
      <main className="main">
        {demo ? (
          <div className="banner" style={{ marginBottom: 16 }}>
            Sample preview. These screens use local demo data and do not place calls or charge a card.
          </div>
        ) : null}
        <Outlet />
      </main>
    </div>
  );
}
