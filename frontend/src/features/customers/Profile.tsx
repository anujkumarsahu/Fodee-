import { Link, useNavigate } from "react-router-dom";
import { AccountSecurity } from "@/features/auth/Recovery";
import { Button, Card, PageHeader } from "@/components/ui";
import { logout } from "@/lib/api";
import { titleCase } from "@/lib/format";
import { useAuth } from "@/store/auth";

export default function Profile() {
  const user = useAuth((s) => s.user);
  const nav = useNavigate();
  if (!user) return null;
  return (
    <div className="mx-auto max-w-xl space-y-4">
      <PageHeader title="My profile" />
      <Card className="space-y-1">
        <p className="text-xl font-semibold">{user.full_name}</p>
        <p className="text-muted">{user.email}</p>
        {user.mobile && <p className="text-muted">{user.mobile}</p>}
        <p className="text-sm">Account type: {titleCase(user.role)}</p>
      </Card>
      <Card className="space-y-2">
        <Link to="/my-payments" className="block font-semibold text-brand-strong">My payments →</Link>
        <Link to="/student-verification" className="block font-semibold text-brand-strong">Student verification →</Link>
        <Link to="/notifications" className="block font-semibold text-brand-strong">Notifications →</Link>
        <Link to="/support" className="block font-semibold text-brand-strong">Help &amp; support →</Link>
      </Card>
      <AccountSecurity />
      <Button variant="outline" className="w-full" onClick={async () => { await logout(); nav("/"); }}>Log out</Button>
    </div>
  );
}
