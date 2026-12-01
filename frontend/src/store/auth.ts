import { create } from "zustand";
import type { User } from "@/types";

/**
 * Token handling (SRS 15.2): the short-lived access token lives in memory only. The refresh token is an
 * HttpOnly SameSite cookie set by the API, so JavaScript never sees it. We keep only a non-secret hint
 * ("a session probably exists") to avoid a pointless refresh call for anonymous visitors.
 */
const HINT_KEY = "fodee.session";
export const hasSessionHint = (): boolean => { try { return localStorage.getItem(HINT_KEY) === "1"; } catch { return true; } };
const setHint = (v: boolean) => { try { if (v) localStorage.setItem(HINT_KEY, "1"); else localStorage.removeItem(HINT_KEY); } catch { /* storage blocked */ } };

interface AuthState {
  access: string | null;
  user: User | null;
  ready: boolean;
  setSession: (access: string, user?: User | null) => void;
  setUser: (user: User | null) => void;
  setReady: () => void;
  clear: () => void;
}

export const useAuth = create<AuthState>((set) => ({
  access: null,
  user: null,
  ready: false,
  setSession: (access, user = null) => {
    setHint(true);
    set((s) => ({ access, user: user ?? s.user }));
  },
  setUser: (user) => set({ user }),
  setReady: () => set({ ready: true }),
  clear: () => { setHint(false); set({ access: null, user: null }); },
}));

export const ADMIN_ROLES = ["super_admin", "admin"] as const;
export const RESTAURANT_ROLES = ["restaurant_owner", "restaurant_staff"] as const;
