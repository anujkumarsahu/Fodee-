import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, DataTable, Input, Loading, Modal, PageHeader, Select } from "@/components/ui";
import { api, list } from "@/lib/api";
import { titleCase } from "@/lib/format";
import { useAuth } from "@/store/auth";
import type { Role } from "@/types";

interface U { id: number; email: string; full_name: string; mobile: string; role: Role; is_active: boolean; password?: string }
const ROLES: Role[] = ["customer", "restaurant_owner", "restaurant_staff", "marketing_manager", "finance_manager", "support_staff", "admin", "super_admin"];

export default function AdminUsers() {
  const me = useAuth((s) => s.user);
  const [search, setSearch] = useState("");
  const [role, setRole] = useState("");
  const q = useQuery({ queryKey: ["users", search, role], queryFn: () => list<U>(`/admin/users/?ordering=email${search ? `&search=${encodeURIComponent(search)}` : ""}${role ? `&role=${role}` : ""}`) });
  const [d, setD] = useState<U | null>(null);
  const save = useAction((u: U) => api(u.id ? `/admin/users/${u.id}/` : "/admin/users/", { method: u.id ? "PATCH" : "POST", body: u.password ? u : { ...u, password: undefined } }),
    { success: "User saved", invalidate: [["users", search, role]], onSuccess: () => setD(null) });
  const assignable = ROLES.filter((r) => me?.role === "super_admin" || !["admin", "super_admin"].includes(r));
  return (
    <div className="space-y-4">
      <PageHeader title="Users" subtitle="Accounts and roles" action={<Button onClick={() => setD({ id: 0, email: "", full_name: "", mobile: "", role: "support_staff", is_active: true, password: "" })}>+ Add user</Button>} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Input label="Search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Email or name" />
        <Select label="Role" value={role} onChange={(e) => setRole(e.target.value)}><option value="">All roles</option>{ROLES.map((r) => <option key={r} value={r}>{titleCase(r)}</option>)}</Select>
      </div>
      {q.isLoading ? <Loading /> : <DataTable rows={q.data!} columns={[
        { header: "Name", cell: (u) => <b>{u.full_name}</b> }, { header: "Email", cell: (u) => u.email }, { header: "Role", cell: (u) => titleCase(u.role) },
        { header: "Status", cell: (u) => <Badge value={u.is_active ? "active" : "inactive"} /> },
        { header: "", cell: (u) => <Button variant="outline" onClick={() => setD({ ...u, password: "" })}>Edit</Button> }]} />}
      <Modal open={!!d} title={d?.id ? "Edit user" : "Add user"} onClose={() => setD(null)}>
        {d && <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate(d); }}>
          <Input label="Full name" required value={d.full_name} onChange={(e) => setD({ ...d, full_name: e.target.value })} />
          <Input label="Email" type="email" required disabled={!!d.id} value={d.email} onChange={(e) => setD({ ...d, email: e.target.value })} />
          <Input label="Mobile" value={d.mobile} onChange={(e) => setD({ ...d, mobile: e.target.value })} />
          <Select label="Role" value={d.role} onChange={(e) => setD({ ...d, role: e.target.value as Role })}>{(assignable.includes(d.role) ? assignable : [...assignable, d.role]).map((r) => <option key={r} value={r}>{titleCase(r)}</option>)}</Select>
          <Input label={d.id ? "New password (leave blank to keep)" : "Password"} type="password" required={!d.id} autoComplete="new-password" value={d.password ?? ""} onChange={(e) => setD({ ...d, password: e.target.value })} />
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={d.is_active} onChange={(e) => setD({ ...d, is_active: e.target.checked })} /> Account active</label>
          <Button type="submit" className="w-full" loading={save.isPending}>Save</Button>
        </form>}
      </Modal>
    </div>
  );
}
