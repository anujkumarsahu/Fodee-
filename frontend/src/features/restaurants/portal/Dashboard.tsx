import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Badge, Card, EmptyState, Loading, PageHeader, Stat } from "@/components/ui";
import { api, list } from "@/lib/api";
import { money } from "@/lib/format";
import type { Payment } from "@/types";
import { useMyRestaurants } from "../useMyRestaurant";

export default function PortalDashboard() {
  const m = useMyRestaurants();
  const totals = useQuery({ queryKey: ["settlement-summary"], queryFn: () => api<{ gross: string; fee: string; payable: string }>("/settlements/summary/") });
  const pays = useQuery({ queryKey: ["payments", "portal"], queryFn: () => list<Payment>("/payments/?ordering=-created_at") });
  if (m.isLoading) return <Loading />;
  if (!m.restaurant) return <EmptyState title="No restaurant linked to your account" hint="Ask Fodee admin to link your restaurant." />;
  const cur = m.branch?.currency ?? "USD";
  const ok = (pays.data ?? []).filter((p) => ["successful", "partially_refunded"].includes(p.status));
  return (
    <div className="space-y-6">
      <PageHeader title={m.restaurant.name} subtitle="Restaurant dashboard" action={<Badge value={m.restaurant.status} />} />
      {m.restaurant.status !== "approved" && <Card className="border-warning/40 bg-warning/5 text-sm">Your listing is <b>{m.restaurant.status}</b>{m.restaurant.rejection_reason && `: ${m.restaurant.rejection_reason}`}. Customers can't see it until Fodee approves it.</Card>}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Paid bills" value={ok.length} />
        <Stat label="Gross sales" value={money(totals.data?.gross ?? 0, cur)} />
        <Stat label="Fodee fee" value={money(totals.data?.fee ?? 0, cur)} />
        <Stat label="You receive" value={money(totals.data?.payable ?? 0, cur)} />
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <Link className="card font-semibold text-brand-strong" to="/restaurant/menu">Manage menu →</Link>
        <Link className="card font-semibold text-brand-strong" to="/restaurant/discounts">Manage discounts →</Link>
        <Link className="card font-semibold text-brand-strong" to="/restaurant/bills">Create a bill →</Link>
      </div>
    </div>
  );
}
