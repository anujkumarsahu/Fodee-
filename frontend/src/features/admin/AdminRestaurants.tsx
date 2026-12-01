import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, ConfirmDialog, DataTable, Input, Loading, Modal, PageHeader, Select } from "@/components/ui";
import { api, list } from "@/lib/api";
import { titleCase } from "@/lib/format";
import type { City, Restaurant, User } from "@/types";

const CATS = ["restaurant", "cafe", "bar", "fast_food", "other"];
interface Draft { slug?: string; name: string; category: string; cuisine: string; description: string; contact_email: string; phone: string; owner_email?: string; city?: string; address?: string }

export default function AdminRestaurants() {
  const [status, setStatus] = useState("");
  const q = useQuery({ queryKey: ["admin-restaurants", status], queryFn: () => list<Restaurant>(`/restaurants/?ordering=name${status ? `&status=${status}` : ""}`) });
  const cities = useQuery({ queryKey: ["cities"], queryFn: () => api<City[]>("/locations/cities/") });
  const [d, setD] = useState<Draft | null>(null);
  const ownerUsers = useQuery({
    queryKey: ["restaurant-owner-users"],
    enabled: !!d && !d.slug,
    queryFn: async () => {
      const [customers, owners] = await Promise.all([
        list<User>("/admin/users/?ordering=email&is_active=true&role=customer"),
        list<User>("/admin/users/?ordering=email&is_active=true&role=restaurant_owner"),
      ]);
      return [...customers, ...owners].sort((a, b) => a.email.localeCompare(b.email));
    },
  });
  const [del, setDel] = useState<Restaurant | null>(null);
  const [reject, setReject] = useState<{ r: Restaurant; reason: string } | null>(null);
  const inv = [["admin-restaurants", status], ["my-restaurants"]];

  const save = useAction(async (x: Draft) => {
    if (x.slug) return api(`/restaurants/${x.slug}/`, { method: "PATCH", body: x });
    const r = await api<Restaurant>("/restaurants/", { method: "POST", body: x });
    if (x.city && x.address) await api("/restaurants/branches/", { method: "POST", body: { restaurant: r.id, city: cities.data?.find((c) => c.slug === x.city)?.id, name: "Main", address: x.address } });
    return r;
  }, { success: "Restaurant saved", invalidate: inv, onSuccess: () => setD(null) });
  const act = useAction((a: { r: Restaurant; op: string; reason?: string }) => api(`/restaurants/${a.r.slug}/${a.op}/`, { method: "POST", body: { reason: a.reason ?? "" } }),
    { success: "Updated", invalidate: inv, onSuccess: () => setReject(null) });
  const remove = useAction((r: Restaurant) => api(`/restaurants/${r.slug}/`, { method: "DELETE" }), { success: "Restaurant deleted", invalidate: inv, onSuccess: () => setDel(null) });
  const set = (p: Partial<Draft>) => setD({ ...d!, ...p });

  return (
    <div className="space-y-4">
      <PageHeader title="Food joints" subtitle="Onboard, approve, edit and remove" action={<Button onClick={() => setD({ name: "", category: "restaurant", cuisine: "", description: "", contact_email: "", phone: "", owner_email: "", city: "phoenix" })}>+ Onboard food joint</Button>} />
      <div className="max-w-xs"><Select label="Status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All</option>{["pending", "approved", "rejected", "suspended"].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}</Select></div>
      {q.isLoading ? <Loading /> : <DataTable rows={q.data!} columns={[
        { header: "Name", cell: (r) => <b>{r.name}</b> }, { header: "Type", cell: (r) => titleCase(r.category) },
        { header: "City", cell: (r) => r.branches.map((b) => titleCase(b.city_slug)).join(", ") || "—" },
        { header: "Status", cell: (r) => <Badge value={r.status} /> },
        { header: "Actions", cell: (r) => (
          <div className="flex flex-wrap gap-1">
            {(r.status === "pending" || r.status === "rejected") && <Button variant="success" onClick={() => act.mutate({ r, op: "approve" })}>Approve</Button>}
            {r.status === "pending" && <Button variant="outline" onClick={() => setReject({ r, reason: "" })}>Reject</Button>}
            {r.status === "approved" && <Button variant="outline" onClick={() => act.mutate({ r, op: "suspend", reason: "Suspended by admin" })}>Suspend</Button>}
            {r.status === "suspended" && <Button variant="outline" onClick={() => act.mutate({ r, op: "reactivate" })}>Reactivate</Button>}
            <Button variant="outline" onClick={() => setD({ slug: r.slug, name: r.name, category: r.category, cuisine: r.cuisine, description: r.description, contact_email: "", phone: "" })}>Edit</Button>
            <Button variant="danger" onClick={() => setDel(r)}>Delete</Button>
          </div>) }]} />}
      <Modal open={!!d} title={d?.slug ? "Edit food joint" : "Onboard food joint"} onClose={() => setD(null)}>
        {d && <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate(d); }}>
          <Input label="Name" required value={d.name} onChange={(e) => set({ name: e.target.value })} />
          <Select label="Type" value={d.category} onChange={(e) => set({ category: e.target.value })}>{CATS.map((c) => <option key={c} value={c}>{titleCase(c)}</option>)}</Select>
          <Input label="Cuisine" value={d.cuisine} onChange={(e) => set({ cuisine: e.target.value })} />
          <Input label="Description" value={d.description} onChange={(e) => set({ description: e.target.value })} />
          <Input label="Contact email" type="email" required={!d.slug} value={d.contact_email} onChange={(e) => set({ contact_email: e.target.value })} />
          <Input label="Phone" value={d.phone} onChange={(e) => set({ phone: e.target.value })} />
          {!d.slug && <>
            <Select label="Owner account" required value={d.owner_email ?? ""} disabled={ownerUsers.isLoading || !ownerUsers.data?.length} onChange={(e) => set({ owner_email: e.target.value })}>
              <option value="" disabled>
                {ownerUsers.isLoading ? "Loading users..." : ownerUsers.data?.length ? "Select an existing user" : "No active customers or restaurant owners found"}
              </option>
              {ownerUsers.data?.map((user) => <option key={user.id} value={user.email}>{user.full_name || user.email} · {user.email}</option>)}
            </Select>
            {ownerUsers.isError && <p role="alert" className="field-error">{ownerUsers.error instanceof Error ? ownerUsers.error.message : "Could not load users."}</p>}
            <Select label="City" value={d.city} onChange={(e) => set({ city: e.target.value })}>{cities.data?.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}</Select>
            <Input label="Street address" required value={d.address ?? ""} onChange={(e) => set({ address: e.target.value })} /></>}
          <Button type="submit" className="w-full" loading={save.isPending}>Save</Button>
        </form>}
      </Modal>
      <Modal open={!!reject} title="Reject food joint" onClose={() => setReject(null)}>
        {reject && <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); act.mutate({ r: reject.r, op: "reject", reason: reject.reason }); }}>
          <Input label="Reason (required)" required value={reject.reason} onChange={(e) => setReject({ ...reject, reason: e.target.value })} />
          <Button type="submit" variant="danger" className="w-full">Reject</Button></form>}
      </Modal>
      <ConfirmDialog open={!!del} danger title="Delete food joint?" message={`“${del?.name}” will be hidden from customers. Financial records are kept.`} confirmLabel="Delete" loading={remove.isPending} onCancel={() => setDel(null)} onConfirm={() => del && remove.mutate(del)} />
    </div>
  );
}
