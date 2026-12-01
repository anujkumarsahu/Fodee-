import { useQuery } from "@tanstack/react-query";
import { Badge, DataTable, Loading, PageHeader, Stat } from "@/components/ui";
import { api, list } from "@/lib/api";
import { formatDate, money, titleCase } from "@/lib/format";
import type { SettlementBatch, SettlementLine } from "@/types";

export default function Settlements() {
  const sum = useQuery({ queryKey: ["settlement-summary"], queryFn: () => api<{ gross: string; fee: string; payable: string }>("/settlements/summary/") });
  const lines = useQuery({ queryKey: ["settlement-lines"], queryFn: () => list<SettlementLine>("/settlements/details/?ordering=-created_at") });
  const batches = useQuery({ queryKey: ["settlement-batches"], queryFn: () => list<SettlementBatch>("/settlements/batches/") });
  if (lines.isLoading) return <Loading />;
  const cur = lines.data?.[0]?.currency ?? "USD";
  return (
    <div className="space-y-6">
      <PageHeader title="Settlements" subtitle="What Fodee owes you after its service charge" />
      <div className="grid grid-cols-3 gap-3">
        <Stat label="Gross" value={money(sum.data?.gross ?? 0, cur)} /><Stat label="Fodee fee" value={money(sum.data?.fee ?? 0, cur)} /><Stat label="Payable to you" value={money(sum.data?.payable ?? 0, cur)} />
      </div>
      <h2 className="text-lg">Payout batches</h2>
      <DataTable rows={batches.data ?? []} columns={[
        { header: "Created", cell: (b) => formatDate(b.created_at) }, { header: "Amount", cell: (b) => money(b.total_payable, b.currency) },
        { header: "Reference", cell: (b) => b.payout_reference || "—" }, { header: "Status", cell: (b) => <Badge value={b.status} /> }]} />
      <h2 className="text-lg">Ledger</h2>
      <DataTable rows={lines.data ?? []} columns={[
        { header: "Bill", cell: (l) => l.bill_number }, { header: "Type", cell: (l) => titleCase(l.entry_type) },
        { header: "Gross", cell: (l) => money(l.gross_amount, l.currency) }, { header: "Fee", cell: (l) => money(l.fodee_fee, l.currency) },
        { header: "Payable", cell: (l) => <b>{money(l.restaurant_payable, l.currency)}</b> }]} />
    </div>
  );
}
