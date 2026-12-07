import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, EmptyState, ErrorState, Input, Loading, Modal, PageHeader, Select } from "@/components/ui";
import { api, list } from "@/lib/api";
import { formatDate, titleCase } from "@/lib/format";
import { useAuth } from "@/store/auth";

interface Msg { id: number; author_email: string; body: string; is_internal: boolean; created_at: string }
interface Ticket { id: number; number: string; category: string; subject: string; status: string; priority: string; due_at: string | null; sla_breached: boolean; resolution_code: string; messages: Msg[]; created_at: string }
const CATS = ["complaint", "incorrect_bill", "discount_not_applied", "payment_dispute", "refund", "fraud", "privacy", "payout_delay", "commission", "other"];
const STATUSES = ["open", "triage", "in_progress", "waiting_customer", "waiting_venue", "escalated", "resolved", "closed", "reopened"];
const STAFF = ["super_admin", "admin", "support_staff"];

/** Customers raise and follow tickets; support/admin staff triage the same list (internal notes are staff-only). */
export default function Support() {
  const role = useAuth((s) => s.user?.role);
  const staff = !!role && STAFF.includes(role);
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const q = useQuery({ queryKey: ["tickets", status], queryFn: () => list<Ticket>(`/support/tickets/?ordering=-created_at${status ? `&status=${status}` : ""}`) });
  const current = q.data?.find((t) => t.id === open);
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <PageHeader title={staff ? "Support inbox" : "Help & support"} subtitle={staff ? "Triage customer issues" : "Payment problem or complaint? Tell us."}
        action={!staff ? <Button onClick={() => setCreating(true)}>New request</Button> : undefined} />
      {staff && <div className="max-w-xs"><Select label="Status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All</option>{STATUSES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}</Select></div>}
      {q.isLoading ? <Loading /> : q.isError ? <ErrorState error={q.error} retry={() => q.refetch()} />
        : !q.data!.length ? <EmptyState title="No requests" hint={staff ? "Nothing to triage." : "Create a request if you need help."} />
        : q.data!.map((t) => (
          <button key={t.id} className="card block w-full text-left hover:shadow-md" onClick={() => setOpen(t.id)}>
            <div className="flex items-center justify-between gap-2"><p className="font-semibold">{t.subject}</p><span className="flex items-center gap-1">{t.sla_breached && <Badge value="overdue" tone="danger" />}{staff && <Badge value={t.priority} />}<Badge value={t.status} /></span></div>
            <p className="text-sm text-muted">{t.number} · {titleCase(t.category)} · {formatDate(t.created_at)} · {t.messages.length} message{t.messages.length === 1 ? "" : "s"}</p>
          </button>))}
      <NewTicket open={creating} onClose={() => setCreating(false)} />
      {current && <Thread ticket={current} staff={staff} onClose={() => setOpen(null)} />}
    </div>
  );
}

function NewTicket({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [f, setF] = useState({ category: "payment_dispute", subject: "", message: "" });
  const save = useAction(() => api("/support/tickets/", { method: "POST", body: f }), { success: "Request sent. We'll reply soon.", invalidate: [["tickets"]], onSuccess: () => { onClose(); setF({ ...f, subject: "", message: "" }); } });
  return (
    <Modal open={open} title="New support request" onClose={onClose}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined); }}>
        <Select label="Topic" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{CATS.map((c) => <option key={c} value={c}>{titleCase(c)}</option>)}</Select>
        <Input label="Subject" required maxLength={200} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} />
        <label className="block"><span className="label">Details</span><textarea required className="input" rows={4} value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} /></label>
        <Button type="submit" className="w-full" loading={save.isPending}>Send</Button>
      </form>
    </Modal>
  );
}

function Thread({ ticket, staff, onClose }: { ticket: Ticket; staff: boolean; onClose: () => void }) {
  const [body, setBody] = useState("");
  const [internal, setInternal] = useState(false);
  const reply = useAction(() => api(`/support/tickets/${ticket.id}/reply/`, { method: "POST", body: { body, is_internal: internal } }), { invalidate: [["tickets"]], onSuccess: () => setBody("") });
  const setStatus = useAction((status: string) => api(`/support/tickets/${ticket.id}/`, { method: "PATCH", body: ["resolved", "closed"].includes(status) ? { status, resolution_code: (window.prompt("Resolution code (for example refund_issued, info_provided, no_issue_found)", ticket.resolution_code || "resolved") ?? "").trim() } : { status } }), { success: "Status updated", invalidate: [["tickets"]] });
  return (
    <Modal open title={ticket.subject} onClose={onClose}>
      <div className="space-y-3">
        <div className="flex items-center justify-between"><Badge value={ticket.status} />{staff && <div className="w-40"><Select label="" aria-label="Change status" value={ticket.status} onChange={(e) => setStatus.mutate(e.target.value)}>{STATUSES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}</Select></div>}</div>
        <ul className="max-h-72 space-y-2 overflow-y-auto">
          {ticket.messages.map((m) => (
            <li key={m.id} className={`rounded-xl p-3 text-sm ${m.is_internal ? "bg-warning/10" : "bg-gray-50"}`}>
              <p className="text-xs text-muted">{m.author_email}{m.is_internal && " · internal note"} · {formatDate(m.created_at)}</p><p>{m.body}</p></li>))}
        </ul>
        {ticket.status !== "closed" && (
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); reply.mutate(undefined); }}>
            <textarea required aria-label="Reply" className="input" rows={3} value={body} onChange={(e) => setBody(e.target.value)} />
            {staff && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={internal} onChange={(e) => setInternal(e.target.checked)} /> Internal note (hidden from customer)</label>}
            <Button type="submit" loading={reply.isPending}>Send reply</Button>
          </form>)}
      </div>
    </Modal>
  );
}
