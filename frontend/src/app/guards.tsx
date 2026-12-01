import { Navigate, Outlet, useLocation } from "react-router-dom";
import { Loading } from "@/components/ui";
import { homeFor } from "@/lib/api";
import { useAuth } from "@/store/auth";
import type { Role } from "@/types";

/** UI-level gate only. The backend enforces every permission; this just avoids showing dead screens. */
export function RequireRole({ roles }: { roles: readonly Role[] }) {
  const { user, ready } = useAuth();
  const loc = useLocation();
  if (!ready) return <Loading />;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  if (!roles.includes(user.role)) return <Navigate to={homeFor(user.role)} replace />;
  return <Outlet />;
}
