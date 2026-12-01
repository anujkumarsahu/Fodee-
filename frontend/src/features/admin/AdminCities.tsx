import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, DataTable, Input, Loading, Modal, PageHeader } from "@/components/ui";
import { api, list } from "@/lib/api";
import type { City } from "@/types";

type D = Partial<City> & { name: string; slug: string; country_name?: string; language?: string; payment_provider?: string };
const blank = (): D => ({ name: "", slug: "", state: "", country_code: "US", country_name: "", currency_code: "USD", timezone: "America/Phoenix", language: "en", tax_rate_percent: "0", payment_provider: "mock", is_active: false });

/** Launching a new city is data entry, not a deployment. */
export default function AdminCities() {
  const q = useQuery({ queryKey: ["cities-admin"], queryFn: () => list<City>("/locations/cities/") });
  const [d, setD] = useState<D | null>(null);
  const save = useAction((x: D) => api(x.id ? `/locations/cities/${x.id}/` : "/locations/cities/", { method: x.id ? "PATCH" : "POST", body: x }),
    { success: "City saved", invalidate: [["cities-admin"], ["cities"]], onSuccess: () => setD(null) });
  const toggle = useAction((c: City) => api(`/locations/cities/${c.id}/`, { method: "PATCH", body: { is_active: !c.is_active } }), { invalidate: [["cities-admin"], ["cities"]] });
  const set = (p: Partial<D>) => setD({ ...d!, ...p });
  if (q.isLoading) return <Loading />;
  return (
    <div className="space-y-4">
      <PageHeader title="Cities" subtitle="Currency, timezone, tax and payment provider per city" action={<Button onClick={() => setD(blank())}>+ Add city</Button>} />
      <DataTable rows={q.data!} columns={[
        { header: "City", cell: (c) => <b>{c.name}, {c.state}</b> }, { header: "Currency", cell: (c) => c.currency_code }, { header: "Timezone", cell: (c) => c.timezone },
        { header: "Tax", cell: (c) => `${Number(c.tax_rate_percent)}%` }, { header: "Status", cell: (c) => <Badge value={c.is_active ? "active" : "inactive"} /> },
        { header: "", cell: (c) => <div className="flex gap-1"><Button variant="outline" onClick={() => setD(c)}>Edit</Button><Button variant="outline" onClick={() => toggle.mutate(c)}>{c.is_active ? "Deactivate" : "Activate"}</Button></div> }]} />
      <Modal open={!!d} title={d?.id ? "Edit city" : "Add city"} onClose={() => setD(null)}>
        {d && <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(d); }}>
          <Input label="Name" required value={d.name} onChange={(e) => set({ name: e.target.value })} />
          <Input label="Slug" required disabled={!!d.id} value={d.slug} onChange={(e) => set({ slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-") })} />
          <Input label="State / region" value={d.state ?? ""} onChange={(e) => set({ state: e.target.value })} />
          <Input label="Country" value={d.country_name ?? ""} onChange={(e) => set({ country_name: e.target.value })} />
          <Input label="Country code" maxLength={2} value={d.country_code ?? ""} onChange={(e) => set({ country_code: e.target.value.toUpperCase() })} />
          <Input label="Currency" maxLength={3} value={d.currency_code ?? ""} onChange={(e) => set({ currency_code: e.target.value.toUpperCase() })} />
          <Input label="Timezone (IANA)" value={d.timezone ?? ""} onChange={(e) => set({ timezone: e.target.value })} />
          <Input label="Tax rate (%)" type="number" step="0.01" min="0" value={d.tax_rate_percent ?? "0"} onChange={(e) => set({ tax_rate_percent: e.target.value })} />
          <Input label="Payment provider" value={d.payment_provider ?? ""} onChange={(e) => set({ payment_provider: e.target.value })} />
          <label className="flex items-end gap-2 pb-3 text-sm"><input type="checkbox" checked={!!d.is_active} onChange={(e) => set({ is_active: e.target.checked })} /> Active</label>
          <Button type="submit" className="sm:col-span-2" loading={save.isPending}>Save</Button>
        </form>}
      </Modal>
    </div>
  );
}
