import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Button, Card, Input } from "@/components/ui";
import { api, logout } from "@/lib/api";
import { useAuth } from "@/store/auth";

const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong. Try again.");

export function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setError(""); setBusy(true);
    try { await api("/auth/password/forgot/", { method: "POST", body: { email } }); setDone(true); } catch (err) { setError(msg(err)); } finally { setBusy(false); }
  };
  return (
    <div className="mx-auto max-w-md"><Card>
      <h1 className="mb-2 text-2xl">Forgot your password?</h1>
      {done ? <p role="status">If that email has an account, a reset link is on its way. Check your inbox (and spam). The link works for 1 hour.</p> : (
        <form onSubmit={submit} className="space-y-4">
          <p className="text-sm text-muted">Enter your email and we will send you a link to choose a new password.</p>
          <Input label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          {error && <p role="alert" className="field-error">{error}</p>}
          <Button type="submit" className="w-full" loading={busy}>Send reset link</Button>
        </form>)}
      <p className="mt-4 text-center text-sm"><Link to="/login" className="font-semibold text-brand-strong">Back to log in</Link></p>
    </Card></div>
  );
}

export function ResetPassword() {
  const [p] = useSearchParams();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setError("");
    if (password !== confirm) { setError("Passwords do not match."); return; }
    setBusy(true);
    try { await api("/auth/password/reset/", { method: "POST", body: { uid: p.get("uid"), token: p.get("token"), password } }); setDone(true); } catch (err) { setError(msg(err)); } finally { setBusy(false); }
  };
  return (
    <div className="mx-auto max-w-md"><Card>
      <h1 className="mb-2 text-2xl">Choose a new password</h1>
      {done ? <p role="status">Password updated. <Link to="/login" className="font-semibold text-brand-strong">Log in</Link></p> : (
        <form onSubmit={submit} className="space-y-4">
          <Input label="New password" type="password" autoComplete="new-password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} />
          <Input label="Confirm new password" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          {error && <p role="alert" className="field-error">{error}</p>}
          <Button type="submit" className="w-full" loading={busy}>Update password</Button>
        </form>)}
    </Card></div>
  );
}

export function VerifyEmail() {
  const [p] = useSearchParams();
  const [state, setState] = useState<"working" | "ok" | "bad">("working");
  useEffect(() => {
    api("/auth/email/verify/", { method: "POST", body: { token: p.get("token") } }).then(() => setState("ok"), () => setState("bad"));
  }, [p]);
  return (
    <div className="mx-auto max-w-md"><Card>
      <h1 className="mb-2 text-2xl">Email confirmation</h1>
      <p role="status">{state === "working" ? "Confirming…" : state === "ok" ? "Your email is confirmed. Thank you!" : "This link is invalid or has expired. Log in and request a new one from your profile."}</p>
      <p className="mt-4 text-sm"><Link to="/" className="font-semibold text-brand-strong">Go to Fodee</Link></p>
    </Card></div>
  );
}

/** Used on the profile page: change password and confirm email. */
export function AccountSecurity() {
  const user = useAuth((s) => s.user);
  const nav = useNavigate();
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!user) return null;
  const change = async (e: React.FormEvent) => {
    e.preventDefault(); setError(""); setBusy(true);
    try { await api("/auth/password/change/", { method: "POST", body: { current_password: cur, new_password: next } }); await logout(); nav("/login"); } catch (err) { setError(msg(err)); } finally { setBusy(false); }
  };
  const resend = async () => { try { await api("/auth/email/resend/", { method: "POST", body: {} }); setNote("Confirmation email sent. Check your inbox."); } catch (err) { setError(msg(err)); } };
  return (
    <Card className="space-y-3">
      <h2 className="text-lg">Account security</h2>
      <p className="text-sm">Email: {user.email_verified ? <span className="font-semibold text-green-700">confirmed</span> : <>not confirmed. <button type="button" className="font-semibold text-brand-strong underline" onClick={resend}>Send confirmation email</button></>}</p>
      {note && <p role="status" className="text-sm">{note}</p>}
      <form onSubmit={change} className="space-y-3">
        <Input label="Current password" type="password" autoComplete="current-password" required value={cur} onChange={(e) => setCur(e.target.value)} />
        <Input label="New password" type="password" autoComplete="new-password" required minLength={8} value={next} onChange={(e) => setNext(e.target.value)} />
        {error && <p role="alert" className="field-error">{error}</p>}
        <Button type="submit" variant="outline" loading={busy}>Change password</Button>
      </form>
    </Card>
  );
}
