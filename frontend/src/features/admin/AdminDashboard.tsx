import { useQuery } from "@tanstack/react-query";
import { ErrorState, Loading, PageHeader, Stat } from "@/components/ui";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import type { Dashboard } from "@/types";

export default function AdminDashboard() {
  const q = useQuery({ queryKey: ["admin-dashboard"], queryFn: () => api<Dashboard>("/admin/dashboard/") });
  if (q.isLoading) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const d = q.data!;
  return (
    <div>
      <PageHeader title="Admin dashboard" subtitle="Platform overview" />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Customers" value={d.customers} hint={`${d.active_customers} active`} />
        <Stat label="Verified students" value={d.verified_students} />
        <Stat label="Restaurants" value={d.restaurants} hint={`${d.active_restaurants} active`} />
        <Stat label="Awaiting approval" value={d.pending_restaurant_approvals} />
        <Stat label="Dining transactions" value={d.dining_transactions} />
        <Stat label="Payment volume" value={money(d.payment_volume)} />
        <Stat label="Discounts given" value={money(d.total_discounts)} />
        <Stat label="Fodee revenue" value={money(d.fodee_revenue)} />
        <Stat label="Pending settlements" value={d.pending_settlements} />
        <Stat label="Failed payments" value={d.failed_payments} />
      </div>
    </div>
  );
}
