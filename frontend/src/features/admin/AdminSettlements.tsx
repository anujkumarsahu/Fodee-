import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, Card, DataTable, Input, Loading, PageHeader, Select } from "@/components/ui";
import { api, list } from "@/lib/api";
import { formatDate, money, titleCase } from "@/lib/format";
import type { Restaurant, SettlementBatch } from "@/types";

const NEXT: Record<string, string[]> = { pending: ["processing", "on_hold"], processing: ["completed", "failed", "on_hold"], completed: ["reconciled"], on_hold: ["processing"], failed: ["processing"], reconciled: [] };

export default function AdminSettlements() {
  const batches = useQuery({ queryKey: ["batches-admin"], queryFn: () => list<SettlementBatch>("/settlements/batches/?ordering=-created_at") });
  const rest = useQuery({ queryKey: ["admin-restaurants", ""], queryFn: () => list<Restaurant>("/restaurants/?ordering=name") });
  const [rid, setRid] = useState("");
  const [ref, setRef] = useState<Record<number, string>>({});
  const gen = useAction(() => api("/settlements/batches/generate/", { method: "POST", body: { restaurant: Number(rid) } }), { success: "Batch generated", invalidate: [["batches-admin"]] });
  const move = useAction((x: { b: SettlementBatch; status: string }) => api(`/settlements/batches/${x.b.id}/transition/`, { method: "POST", body: { status: x.status, payout_reference: ref[x.b.id] ?? x.b.payout_reference, failure_reason: x.status === "failed" ? "Marked failed by finance" : "" } }), { success: "Batch updated", invalidate: [["batches-admin"]] });
  if (batches.isLoading) return <Loading />;
  return (
    <div className="space-y-4">
      <PageHeader title="Settlements" subtitle="Pay food joints after the Fodee service charge" />
      <Card className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="flex-1"><Select label="Generate batch for" value={rid} onChange={(e) => setRid(e.target.value)}><option value="">Select restaurant…</option>{rest.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</Select></div>
        <Button disabled={!rid} loading={gen.isPending} onClick={() => gen.mutate(undefined)}>Generate</Button>
      </Card>
      <DataTable rows={batches.data ?? []} columns={[
        { header: "Created", cell: (b) => formatDate(b.created_at) }, { header: "Restaurant", cell: (b) => b.restaurant_name },
        { header: "Amount", cell: (b) => <b>{money(b.total_payable, b.currency)}</b> }, { header: "Status", cell: (b) => <Badge value={b.status} /> },
        { header: "Payout ref", cell: (b) => <Input label="" aria-label="Payout reference" defaultValue={b.payout_reference} onChange={(e) => setRef({ ...ref, [b.id]: e.target.value })} /> },
        { header: "Move to", cell: (b) => <div className="flex flex-wrap gap-1">{(NEXT[b.status] ?? []).map((s) => <Button key={s} variant="outline" onClick={() => move.mutate({ b, status: s })}>{titleCase(s)}</Button>)}</div> }]} />
    </div>
  );
}
