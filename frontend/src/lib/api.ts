import { hasSessionHint, useAuth } from "@/store/auth";
import type { Page, User } from "@/types";

const BASE = "/api/v1";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public fields?: Record<string, string>) {
    super(message);
  }
}

function describe(payload: unknown): { message: string; code: string; fields?: Record<string, string> } {
  const err = (payload as { error?: { code?: string; message?: unknown } } | undefined)?.error;
  const raw = err?.message ?? payload;
  const code = err?.code ?? "error";
  if (typeof raw === "string") return { message: raw, code };
  if (raw && typeof raw === "object") {
    const fields: Record<string, string> = {};
    const parts: string[] = [];
    for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
      const text = Array.isArray(v) ? v.join(" ") : typeof v === "string" ? v : JSON.stringify(v);
      fields[k] = text;
      parts.push(k === "non_field_errors" || k === "detail" ? text : `${k.replace(/_/g, " ")}: ${text}`);
    }
    return { message: parts.join(" · ") || "Something went wrong.", code, fields };
  }
  return { message: "Something went wrong.", code };
}

let refreshing: Promise<boolean> | null = null;

const WEB = { "X-Fodee-Client": "web" } as const;

/** Exchange the HttpOnly refresh cookie for a new access token. */
export async function refreshSession(): Promise<boolean> {
  if (!hasSessionHint()) return false;
  refreshing ??= (async () => {
    try {
      const res = await fetch(`${BASE}/auth/token/refresh/`, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", ...WEB }, body: "{}" });
      if (!res.ok) { useAuth.getState().clear(); return false; }
      useAuth.getState().setSession((await res.json()).access);
      return true;
    } catch { return false; } finally { refreshing = null; }
  })();
  return refreshing;
}

interface Opts { method?: string; body?: unknown; headers?: Record<string, string>; form?: FormData }

export async function api<T = unknown>(path: string, opts: Opts = {}, retried = false): Promise<T> {
  const { access } = useAuth.getState();
  const headers: Record<string, string> = { ...(opts.headers ?? {}) };
  if (access) headers.Authorization = `Bearer ${access}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.body); }

  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, { method: opts.method ?? "GET", headers, body });
  } catch {
    throw new ApiError(0, "network", "Can't reach Fodee. Check your connection and try again.");
  }
  if (res.status === 401 && !retried && hasSessionHint() && (await refreshSession())) return api<T>(path, opts, true);
  if (res.status === 204) return undefined as T;
  const payload = await res.json().catch(() => undefined);
  if (!res.ok) {
    const d = describe(payload);
    throw new ApiError(res.status, d.code, d.message, d.fields);
  }
  return payload as T;
}

/** List endpoints are paginated (20/page). Follow `next` so screens never silently truncate; capped for safety. */
export async function list<T>(path: string, maxPages = 25): Promise<T[]> {
  const out: T[] = [];
  let url: string | null = path;
  for (let i = 0; url && i < maxPages; i++) {
    const data: Page<T> | T[] = await api<Page<T> | T[]>(url);
    if (Array.isArray(data)) return data;
    out.push(...data.results);
    url = data.next ? data.next.replace(/^https?:\/\/[^/]+/, "").replace(new RegExp(`^${BASE}`), "") : null;
  }
  return out;
}

export async function login(email: string, password: string): Promise<User> {
  const t = await api<{ access: string }>("/auth/token/", { method: "POST", body: { email, password }, headers: { ...WEB } });
  useAuth.getState().setSession(t.access);
  const me = await api<User>("/auth/me/");
  useAuth.getState().setUser(me);
  return me;
}

export async function logout() {
  await api("/auth/logout/", { method: "POST", body: {}, headers: { ...WEB } }).catch(() => undefined);
  useAuth.getState().clear();
}

export async function restoreSession() {
  try {
    if (await refreshSession()) useAuth.getState().setUser(await api<User>("/auth/me/"));
  } finally {
    useAuth.getState().setReady();
  }
}

export function homeFor(role: User["role"]): string {
  if (role === "super_admin" || role === "admin") return "/admin";
  if (role === "restaurant_owner" || role === "restaurant_staff") return "/restaurant";
  return "/";
}

/** A fresh key per payment attempt; reuse it only when retrying the same attempt. */
export const newIdempotencyKey = (): string => crypto.randomUUID();
