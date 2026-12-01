import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, Card, DataTable, Input, Loading, PageHeader, Select } from "@/components/ui";
import { api, list } from "@/lib/api";
import { titleCase } from "@/lib/format";
import type { Restaurant, ServiceChargeRule } from "@/types";

export default function AdminCommission() {
  const rules = useQuery({ queryKey: ["scr"], queryFn: () => list<ServiceChargeRule>("/settlements/service-charge-rules/") });
  const rest = useQuery({ queryKey: ["admin-restaurants", ""], queryFn: () => list<Restaurant>("/restaurants/?ordering=name") });
  const [f, setF] = useState({ restaurant: "", percentage: "10", fixed_amount: "0", basis: "discounted_subtotal", currency: "USD" });
  const add = useAction(() => api("/settlements/service-charge-rules/", { method: "POST", body: { ...f, restaurant: f.restaurant ? Number(f.restaurant) : null, effective_from: new Date().toISOString().slice(0, 10) } }), { success: "Service charge rule added (applies to new payments only)", invalidate: [["scr"]] });
  const off = useAction((r: ServiceChargeRule) => api(`/settlements/service-charge-rules/${r.id}/`, { method: "PATCH", body: { is_active: false } }), { success: "Rule deactivated", invalidate: [["scr"]] });
  if (rules.isLoading) return <Loading />;
  const name = (id: number | null) => (id ? rest.data?.find((r) => r.id === id)?.name ?? `#${id}` : "All restaurants (default)");
  return (
    <div className="space-y-4">
      <PageHeader title="Service charge" subtitle="Fodee's commission. Changes never alter payments already made." />
      <Card>
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); add.mutate(undefined); }}>
          <Select label="Applies to" value={f.restaurant} onChange={(e) => setF({ ...f, restaurant: e.target.value })}><option value="">All restaurants (default)</option>{rest.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</Select>
          <Select label="Calculated on" value={f.basis} onChange={(e) => setF({ ...f, basis: e.target.value })}>{["original_subtotal", "discounted_subtotal", "total_payable"].map((b) => <option key={b} value={b}>{titleCase(b)}</option>)}</Select>
          <Input label="Percentage (%)" type="number" step="0.01" min="0" value={f.percentage} onChange={(e) => setF({ ...f, percentage: e.target.value })} />
          <Input label="Fixed fee per bill" type="number" step="0.01" min="0" value={f.fixed_amount} onChange={(e) => setF({ ...f, fixed_amount: e.target.value })} />
          <Input label="Currency" value={f.currency} maxLength={3} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} />
          <div className="flex items-end"><Button type="submit" className="w-full" loading={add.isPending}>Add rule</Button></div>
        </form>
      </Card>
      <DataTable rows={rules.data ?? []} columns={[
        { header: "Applies to", cell: (r) => name(r.restaurant) }, { header: "Percent", cell: (r) => `${Number(r.percentage)}%` },
        { header: "Fixed", cell: (r) => `${r.fixed_amount} ${r.currency}` }, { header: "Basis", cell: (r) => titleCase(r.basis) },
        { header: "Status", cell: (r) => <Badge value={r.is_active ? "active" : "inactive"} /> },
        { header: "", cell: (r) => r.is_active ? <Button variant="outline" onClick={() => off.mutate(r)}>Deactivate</Button> : null }]} />
    </div>
  );
}
