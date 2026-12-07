import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, DataTable, EmptyState, ErrorState, Input, Loading, Modal, PageHeader } from "@/components/ui";
import { api, list } from "@/lib/api";
import { formatDate, money, titleCase } from "@/lib/format";

interface Refund { id: number; payment: number; amount: string; currency: string; reason: string; status: string; requested_by: number | null; created_at: string }
interface Dispute { id: number; payment: number; bill_number: string; status: string; amount: string; currency: string; reason: string; evidence_due_at: string | null; evidence_notes: string; created_at: string }

/** Finance maker-checker: large refunds need a second approver; disputes are tracked with evidence and an outcome. */
export default function AdminFinanceControls() {
  const refunds = useQuery({ queryKey: ["refund-queue"], queryFn: () => list<Refund>("/admin/refunds/?status=awaiting_approval") });
  const disputes = useQuery({ queryKey: ["disputes"], queryFn: () => list<Dispute>("/admin/disputes/?ordering=-created_at") });
  const [note, setNote] = useState<{ d: Dispute; text: string } | null>(null);
  const decide = useAction((a: { id: number; op: "approve" | "reject" }) => api(`/admin/refunds/${a.id}/${a.op}/`, { method: "POST", body: { note: a.op === "reject" ? "Rejected by finance" : "" } }), { success: "Done", invalidate: [["refund-queue"]] });
  const evidence = useAction((a: { id: number; notes: string }) => api(`/admin/disputes/${a.id}/evidence/`, { method: "POST", body: { notes: a.notes } }), { success: "Evidence saved", invalidate: [["disputes"]], onSuccess: () => setNote(null) });
  const resolve = useAction((a: { id: number; outcome: "won" | "lost" }) => api(`/admin/disputes/${a.id}/resolve/`, { method: "POST", body: { outcome: a.outcome } }), { success: "Dispute closed", invalidate: [["disputes"]] });
  return (
    <div className="space-y-6">
      <PageHeader title="Finance controls" subtitle="Refund approvals and payment disputes" />
      <section><h2 className="mb-2 text-lg">Refunds waiting for a second approver</h2>
        {refunds.isLoading ? <Loading /> : refunds.isError ? <ErrorState error={refunds.error} /> : (
          <DataTable rows={refunds.data!} empty={<EmptyState title="Nothing waiting" hint="Refunds at or above the approval limit appear here." />} columns={[
            { header: "Date", cell: (r) => formatDate(r.created_at) }, { header: "Payment", cell: (r) => `#${r.payment}` },
            { header: "Amount", cell: (r) => <b>{money(r.amount, r.currency)}</b> }, { header: "Reason", cell: (r) => r.reason || "—" },
            { header: "", cell: (r) => <div className="flex gap-2"><Button variant="success" onClick={() => decide.mutate({ id: r.id, op: "approve" })}>Approve</Button><Button variant="outline" onClick={() => decide.mutate({ id: r.id, op: "reject" })}>Reject</Button></div> }]} />)}
        <p className="mt-1 text-xs text-muted">The person who requested a refund cannot approve it.</p></section>
      <section><h2 className="mb-2 text-lg">Disputes</h2>
        {disputes.isLoading ? <Loading /> : disputes.isError ? <ErrorState error={disputes.error} /> : (
          <DataTable rows={disputes.data!} empty={<EmptyState title="No disputes" />} columns={[
            { header: "Bill", cell: (d) => d.bill_number }, { header: "Amount", cell: (d) => money(d.amount, d.currency) }, { header: "Reason", cell: (d) => d.reason },
            { header: "Evidence due", cell: (d) => d.evidence_due_at ? formatDate(d.evidence_due_at) : "—" }, { header: "Status", cell: (d) => <Badge value={d.status} /> },
            { header: "", cell: (d) => ["open", "evidence_submitted"].includes(d.status) ? (
              <div className="flex flex-wrap gap-1"><Button variant="outline" onClick={() => setNote({ d, text: d.evidence_notes })}>Evidence</Button>
                <Button variant="success" onClick={() => resolve.mutate({ id: d.id, outcome: "won" })}>Won</Button><Button variant="danger" onClick={() => resolve.mutate({ id: d.id, outcome: "lost" })}>Lost</Button></div>) : <span className="text-sm text-muted">{titleCase(d.status)}</span> }]} />)}</section>
      <Modal open={!!note} title="Dispute evidence" onClose={() => setNote(null)}>
        {note && <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); evidence.mutate({ id: note.d.id, notes: note.text }); }}>
          <Input label="Evidence notes (signed bill, QR scan time, delivery proof…)" required value={note.text} onChange={(e) => setNote({ ...note, text: e.target.value })} />
          <Button type="submit" className="w-full" loading={evidence.isPending}>Save evidence</Button></form>}
      </Modal>
    </div>
  );
}
