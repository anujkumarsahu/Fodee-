import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ReviewDialog } from "@/features/reviews/Reviews";
import { Badge, Button, DataTable, EmptyState, ErrorState, Loading, PageHeader } from "@/components/ui";
import { list } from "@/lib/api";
import { formatDate, money } from "@/lib/format";
import type { Payment } from "@/types";

export default function MyPayments() {
  const [reviewing, setReviewing] = useState<number | null>(null);
  const q = useQuery({ queryKey: ["payments"], queryFn: () => list<Payment>("/payments/?ordering=-created_at") });
  if (q.isLoading) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  return (
    <div>
      <PageHeader title="My payments" subtitle="Every bill you've paid through Fodee" />
      <DataTable rows={q.data!} empty={<EmptyState title="No payments yet" action={<Link to="/dining" className="btn-primary">Pay a bill</Link>} />}
        columns={[
          { header: "Date", cell: (p) => formatDate(p.created_at) },
          { header: "Restaurant", cell: (p) => p.restaurant },
          { header: "Bill", cell: (p) => p.bill_number },
          { header: "Saved", cell: (p) => money(p.discount_total, p.currency) },
          { header: "Paid", cell: (p) => <b>{money(p.amount, p.currency)}</b> },
          { header: "Status", cell: (p) => <Badge value={p.status} /> },
          { header: "", cell: (p) => ["successful", "partially_refunded", "refunded", "disputed"].includes(p.status) ? <div className="flex gap-2"><Link to={`/receipt/${p.id}`} className="btn-outline">Receipt</Link>{p.status === "successful" && <Button variant="outline" onClick={() => setReviewing(p.bill)}>Rate</Button>}</div> : null },
        ]} />
      {reviewing !== null && <ReviewDialog open billId={reviewing} onClose={() => setReviewing(null)} />}
    </div>
  );
}
