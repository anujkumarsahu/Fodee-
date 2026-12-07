import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, Card, EmptyState, ErrorState, Input, Loading, Modal, PageHeader, Select } from "@/components/ui";
import { useMyRestaurants } from "@/features/restaurants/useMyRestaurant";
import { api, list } from "@/lib/api";
import { titleCase } from "@/lib/format";
import { useAuth } from "@/store/auth";

interface Req { id: number; restaurant: number; restaurant_name: string; service: string; objective: string; status: string; status_reason: string; consent_release_at: string | null; scheduled_for: string | null; publication_url: string; events: { to: string; at: string; note: string }[]; created_at: string }
const SERVICES = ["listing", "photography", "video", "social", "flyer", "blog", "other"];
const NEXT: Record<string, string[]> = {
  requested: ["eligibility_review", "cancelled"], eligibility_review: ["accepted", "waitlisted", "declined"], waitlisted: ["accepted", "declined"],
  accepted: ["brief_confirmed"], brief_confirmed: ["scheduled"], scheduled: ["in_production"], in_production: ["venue_review"],
  approved: ["published"], published: ["evidence_attached"], evidence_attached: ["completed"],
};

/** Free marketing programme: restaurants request, release and approve; Fodee marketing staff run it to completion with evidence. */
export default function MarketingRequests() {
  const role = useAuth((s) => s.user?.role) ?? "";
  const staff = ["super_admin", "admin", "marketing_manager"].includes(role);
  const mine = useMyRestaurants();
  const q = useQuery({ queryKey: ["mk-requests"], queryFn: () => list<Req>("/marketing/requests/?ordering=-created_at") });
  const [creating, setCreating] = useState(false);
  const [f, setF] = useState({ service: "photography", objective: "" });
  const [step, setStep] = useState<{ r: Req; to: string; value: string } | null>(null);
  const inv = [["mk-requests"]];
  const create = useAction(() => api("/marketing/requests/", { method: "POST", body: { ...f, restaurant: mine.restaurant?.id } }), { success: "Request sent", invalidate: inv, onSuccess: () => { setCreating(false); setF({ ...f, objective: "" }); } });
  const post = useAction((a: { id: number; op: string; body?: object }) => api(`/marketing/requests/${a.id}/${a.op}/`, { method: "POST", body: a.body ?? {} }), { success: "Updated", invalidate: inv, onSuccess: () => setStep(null) });
  const needs = (to: string) => ({ scheduled: "Date and time (YYYY-MM-DD HH:MM)", published: "Publication link", evidence_attached: "Evidence link", declined: "Reason", waitlisted: "Reason" } as Record<string, string>)[to];
  const body = (to: string, v: string) => to === "scheduled" ? { to, scheduled_for: new Date(v).toISOString() } : to === "published" ? { to, publication_url: v } : to === "evidence_attached" ? { to, evidence_url: v } : { to, note: v };
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <PageHeader title="Free marketing" subtitle={staff ? "Marketing requests queue" : "Photography, video, social and more for your venue. Limited each month."} action={!staff ? <Button onClick={() => setCreating(true)}>New request</Button> : undefined} />
      {q.isLoading ? <Loading /> : q.isError ? <ErrorState error={q.error} retry={() => q.refetch()} /> : !q.data!.length ? <EmptyState title="No requests yet" /> : q.data!.map((r) => (
        <Card key={r.id} className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2"><p className="font-semibold">{titleCase(r.service)} · {r.restaurant_name}</p><Badge value={r.status} /></div>
          <p className="text-sm">{r.objective}</p>
          {r.status_reason && <p className="text-sm text-muted">Note: {r.status_reason}</p>}
          <p className="text-xs text-muted">{r.events.map((e) => titleCase(e.to)).join(" → ")}</p>
          <div className="flex flex-wrap gap-2">
            {staff && (NEXT[r.status] ?? []).map((to) => <Button key={to} variant="outline" onClick={() => needs(to) ? setStep({ r, to, value: "" }) : post.mutate({ id: r.id, op: "transition", body: { to } })}>{titleCase(to)}</Button>)}
            {!staff && ["photography", "video"].includes(r.service) && !r.consent_release_at && !["completed", "cancelled", "declined"].includes(r.status) && <Button variant="outline" onClick={() => post.mutate({ id: r.id, op: "release" })}>Give release</Button>}
            {!staff && r.status === "venue_review" && <><Button variant="success" onClick={() => post.mutate({ id: r.id, op: "approve" })}>Approve</Button><Button variant="outline" onClick={() => setStep({ r, to: "changes", value: "" })}>Ask for changes</Button></>}
            {!staff && ["requested", "waitlisted", "accepted", "brief_confirmed", "scheduled"].includes(r.status) && <Button variant="outline" onClick={() => post.mutate({ id: r.id, op: "cancel" })}>Cancel</Button>}
          </div>
        </Card>))}
      <Modal open={creating} title="New marketing request" onClose={() => setCreating(false)}>
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); create.mutate(undefined); }}>
          <Select label="Service" value={f.service} onChange={(e) => setF({ ...f, service: e.target.value })}>{SERVICES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}</Select>
          <Input label="What do you want to achieve?" required maxLength={500} value={f.objective} onChange={(e) => setF({ ...f, objective: e.target.value })} />
          <p className="text-xs text-muted">We cannot promise reach, views or sales. Photo and video need your written release before work starts.</p>
          <Button type="submit" className="w-full" loading={create.isPending}>Send request</Button>
        </form>
      </Modal>
      <Modal open={!!step} title={step?.to === "changes" ? "What should change?" : titleCase(step?.to ?? "")} onClose={() => setStep(null)}>
        {step && <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (step.to === "changes") post.mutate({ id: step.r.id, op: "request_changes", body: { note: step.value } }); else post.mutate({ id: step.r.id, op: "transition", body: body(step.to, step.value) }); }}>
          <Input label={needs(step.to) ?? "Details"} required value={step.value} onChange={(e) => setStep({ ...step, value: e.target.value })} />
          <Button type="submit" className="w-full" loading={post.isPending}>Save</Button></form>}
      </Modal>
    </div>
  );
}
