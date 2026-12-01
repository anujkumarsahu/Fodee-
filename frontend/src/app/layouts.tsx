import { useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { logout } from "@/lib/api";
import { useOnline, useTitle } from "@/lib/hooks";
import { useUnreadCount } from "@/features/notifications/Notifications";
import { useAuth } from "@/store/auth";

const Logo = ({ light }: { light?: boolean }) => (
  <Link to="/" className="flex items-center gap-2">
    <span className="grid h-9 w-9 place-items-center rounded-xl bg-brand-strong font-display text-lg font-bold text-white" aria-hidden="true">F</span>
    <span className={`font-display text-xl font-bold ${light ? "text-white" : "text-navy"}`}>Fodee</span>
  </Link>
);

/** Tab title from the URL, e.g. /admin/audit -> "Audit". Page-specific titles can still override it. */
function useRouteTitle() {
  const seg = useLocation().pathname.split("/").filter(Boolean).pop() ?? "Eat out, pay less";
  useTitle(seg.replace(/-/g, " ").replace(/^\w/, (c) => c.toUpperCase()));
}

const linkCls = ({ isActive }: { isActive: boolean }) =>
  `rounded-lg px-3 py-2 text-sm font-medium transition ${isActive ? "bg-brand/10 text-brand-strong" : "text-ink hover:bg-gray-100"}`;

function useSignOut() {
  const nav = useNavigate();
  const qc = useQueryClient();
  return async () => { await logout(); qc.clear(); nav("/"); };
}

export function CustomerLayout() {
  const { user } = useAuth();
  const signOut = useSignOut();
  const portal = user && user.role !== "customer";
  const { unread } = useUnreadCount();
  const online = useOnline();
  useRouteTitle();
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded-lg focus:bg-white focus:px-3 focus:py-2">Skip to content</a>
      {!online && <div role="status" className="bg-warning px-4 py-2 text-center text-sm font-semibold text-navy">You're offline. Some things won't load until you reconnect.</div>}
      <header className="sticky top-0 z-30 border-b border-line bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4">
          <Logo />
          <nav className="hidden items-center gap-1 md:flex" aria-label="Main">
            <NavLink to="/restaurants" className={linkCls}>Restaurants</NavLink>
            <NavLink to="/offers" className={linkCls}>Offers</NavLink>
            <NavLink to="/dining" className={linkCls}>Pay a bill</NavLink>
            {user?.role === "customer" && <NavLink to="/my-payments" className={linkCls}>My payments</NavLink>}
          </nav>
          <div className="flex items-center gap-2">
            {user ? (
              <>
                {portal && <Link className="btn-outline" to={user.role.includes("admin") ? "/admin" : "/restaurant"}>Dashboard</Link>}
                {user.role === "customer" && (
                  <Link className="btn-outline relative !px-3" to="/notifications" aria-label={`Notifications${unread ? `, ${unread} unread` : ""}`}>
                    <span aria-hidden>🔔</span>
                    {unread > 0 && <span className="absolute -right-1 -top-1 grid h-5 min-w-5 place-items-center rounded-full bg-brand-strong px-1 text-[11px] font-bold text-white">{unread}</span>}
                  </Link>)}
                {user.role === "customer" && <Link className="btn-outline hidden sm:inline-flex" to="/profile">Profile</Link>}
                <button className="btn-outline" onClick={signOut}>Log out</button>
              </>
            ) : (
              <>
                <Link className="btn-outline" to="/login">Log in</Link>
                <Link className="btn-primary hidden sm:inline-flex" to="/register">Sign up</Link>
              </>
            )}
          </div>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 pb-24 md:pb-10"><Outlet /></main>
      <footer className="hidden border-t border-line bg-white py-6 text-center text-sm text-muted md:block">© Fodee · Eat out. Pay less.</footer>
      {/* mobile tab bar */}
      <nav className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-line bg-white pb-[env(safe-area-inset-bottom)] md:hidden" aria-label="Mobile">
        {[["/", "Home"], ["/restaurants", "Explore"], ["/offers", "Offers"], ["/dining", "Pay"], [user ? "/profile" : "/login", user ? "Account" : "Log in"]].map(([to, label]) => (
          <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => `py-3 text-center text-xs font-semibold ${isActive ? "text-brand-strong" : "text-muted"}`}>{label}</NavLink>
        ))}
      </nav>
    </div>
  );
}

export interface NavItem { to: string; label: string; end?: boolean }

export function PortalLayout({ title, items }: { title: string; items: NavItem[] }) {
  const [open, setOpen] = useState(false);
  useRouteTitle();
  const { user } = useAuth();
  const signOut = useSignOut();
  const sidebar = (
    <nav aria-label={title} className="flex h-full flex-col gap-1 p-3">
      <div className="mb-4 px-2"><Logo light /><p className="mt-1 text-xs uppercase tracking-wide text-white/60">{title}</p></div>
      {items.map((i) => (
        <NavLink key={i.to} to={i.to} end={i.end} onClick={() => setOpen(false)}
          className={({ isActive }) => `rounded-lg px-3 py-2.5 text-sm font-medium ${isActive ? "bg-brand-strong text-white" : "text-white/80 hover:bg-white/10"}`}>{i.label}</NavLink>
      ))}
      <div className="mt-auto space-y-1 border-t border-white/10 pt-3 text-sm">
        <p className="truncate px-3 text-white/60">{user?.email}</p>
        <Link to="/" className="block rounded-lg px-3 py-2 text-white/80 hover:bg-white/10">Customer site</Link>
        <button onClick={signOut} className="block w-full rounded-lg px-3 py-2 text-left text-white/80 hover:bg-white/10">Log out</button>
      </div>
    </nav>
  );
  return (
    <div className="min-h-screen md:flex">
      <aside className="hidden w-60 shrink-0 bg-navy md:block">{sidebar}</aside>
      {open && <div className="fixed inset-0 z-40 md:hidden"><div className="absolute inset-0 bg-black/40" onClick={() => setOpen(false)} /><aside className="relative h-full w-64 bg-navy">{sidebar}</aside></div>}
      <div className="min-w-0 flex-1">
        <header className="flex h-14 items-center gap-3 border-b border-line bg-white px-4 md:hidden">
          <button aria-label="Open menu" className="min-h-[44px] min-w-[44px] text-2xl" onClick={() => setOpen(true)}>☰</button>
          <span className="font-display font-bold text-navy">{title}</span>
        </header>
        <main className="mx-auto max-w-6xl p-4 sm:p-6"><Outlet /></main>
      </div>
    </div>
  );
}
