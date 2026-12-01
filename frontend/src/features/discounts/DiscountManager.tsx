import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, Card, ConfirmDialog, EmptyState, Input, Loading, Modal, PageHeader, Select } from "@/components/ui";
import { api, list } from "@/lib/api";
import { days, discountLabel, timeRange, titleCase } from "@/lib/format";
import type { DiscountRule } from "@/types";
import { RestaurantPicker } from "../restaurants/Picker";
import { useMyRestaurants } from "../restaurants/useMyRestaurant";

const KINDS = ["weekday", "happy_hour", "weekend", "student", "campaign", "festival"];
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
type Draft = Partial<DiscountRule> & { name: string; kind: string; value_type: "percent" | "fixed"; value: string; days_of_week: number[] };
const blank = (): Draft => ({ name: "", kind: "weekday", value_type: "percent", value: "10", days_of_week: [0, 1, 2, 3, 4], start_time: "", end_time: "", min_bill_amount: "0", terms: "", is_active: true, stackable: true, student_only: false });

export default function DiscountManager() {
  const m = useMyRestaurants();
  const bid = m.branch?.id;
  const q = useQuery({ queryKey: ["rules", bid], enabled: !!bid, queryFn: () => list<DiscountRule>(`/discounts/rules/?branch=${bid}`) });
  const [d, setD] = useState<Draft | null>(null);
  const [del, setDel] = useState<DiscountRule | null>(null);
  const clean = (x: Draft) => ({ ...x, branch: bid, start_time: x.start_time || null, end_time: x.end_time || null, start_date: x.start_date || null, end_date: x.end_date || null });
  const save = useAction((x: Draft) => api(x.id ? `/discounts/rules/${x.id}/` : "/discounts/rules/", { method: x.id ? "PATCH" : "POST", body: clean(x) }),
    { success: "Discount saved", invalidate: [["rules", bid]], onSuccess: () => setD(null) });
  const remove = useAction((r: DiscountRule) => api(`/discounts/rules/${r.id}/`, { method: "DELETE" }), { success: "Discount deleted", invalidate: [["rules", bid]], onSuccess: () => setDel(null) });
  const toggle = useAction((r: DiscountRule) => api(`/discounts/rules/${r.id}/`, { method: "PATCH", body: { is_active: !r.is_active } }), { invalidate: [["rules", bid]] });
  if (m.isLoading) return <Loading />;
  const cur = m.branch?.currency ?? "USD";
  const set = (p: Partial<Draft>) => setD({ ...d!, ...p });

  return (
    <div className="space-y-4">
      <PageHeader title="Discounts" subtitle="Weekday, happy hour, weekend and student deals" action={<Button onClick={() => setD(blank())}>+ New discount</Button>} />
      <RestaurantPicker m={m} />
      {q.isLoading ? <Loading /> : !q.data?.length ? <EmptyState title="No discounts yet" hint="Create your first happy hour or weekday deal." /> : (
        <div className="grid gap-3 sm:grid-cols-2">
          {q.data.map((r) => (
            <Card key={r.id} className="space-y-1">
              <div className="flex items-center justify-between"><p className="font-display text-xl text-brand-strong">{discountLabel(r.value_type, r.value, cur)}</p>
                <div className="flex gap-1">{r.is_suspended && <Badge value="suspended" />}<Badge value={r.is_active ? "active" : "inactive"} /></div></div>
              <p className="font-semibold">{r.name} <span className="font-normal text-muted">· {titleCase(r.kind)}</span></p>
              <p className="text-sm text-muted">{days(r.days_of_week)} · {timeRange(r.start_time, r.end_time)}{r.student_only && " · students only"}</p>
              <div className="flex gap-1 pt-1"><Button variant="outline" onClick={() => setD({ ...r, start_time: r.start_time?.slice(0, 5) ?? "", end_time: r.end_time?.slice(0, 5) ?? "" })}>Edit</Button>
                <Button variant="outline" onClick={() => toggle.mutate(r)}>{r.is_active ? "Pause" : "Activate"}</Button><Button variant="danger" onClick={() => setDel(r)}>Delete</Button></div>
            </Card>))}
        </div>)}
      <Modal open={!!d} title={d?.id ? "Edit discount" : "New discount"} onClose={() => setD(null)}>
        {d && (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate(d); }}>
            <Input label="Name" required value={d.name} onChange={(e) => set({ name: e.target.value })} />
            <div className="grid grid-cols-2 gap-3">
              <Select label="Type" value={d.kind} onChange={(e) => set({ kind: e.target.value, student_only: e.target.value === "student" ? true : d.student_only })}>{KINDS.map((k) => <option key={k} value={k}>{titleCase(k)}</option>)}</Select>
              <Select label="Value is" value={d.value_type} onChange={(e) => set({ value_type: e.target.value as "percent" | "fixed" })}><option value="percent">Percent (%)</option><option value="fixed">Fixed ({cur})</option></Select>
            </div>
            <Input label="Value" type="number" step="0.01" min="0" required value={d.value} onChange={(e) => set({ value: e.target.value })} />
            <fieldset><legend className="label">Days</legend><div className="flex flex-wrap gap-1.5">
              {DAYS.map((n, i) => { const on = d.days_of_week.includes(i); return <button type="button" key={n} aria-pressed={on} onClick={() => set({ days_of_week: on ? d.days_of_week.filter((x) => x !== i) : [...d.days_of_week, i].sort() })} className={`rounded-full px-3 py-1.5 text-sm font-semibold ${on ? "bg-brand-strong text-white" : "border border-line bg-white"}`}>{n}</button>; })}
            </div></fieldset>
            <div className="grid grid-cols-2 gap-3"><Input label="From time" type="time" value={d.start_time ?? ""} onChange={(e) => set({ start_time: e.target.value })} /><Input label="To time" type="time" value={d.end_time ?? ""} onChange={(e) => set({ end_time: e.target.value })} /></div>
            <div className="grid grid-cols-2 gap-3"><Input label="Start date" type="date" value={d.start_date ?? ""} onChange={(e) => set({ start_date: e.target.value })} /><Input label="End date" type="date" value={d.end_date ?? ""} onChange={(e) => set({ end_date: e.target.value })} /></div>
            <Input label={`Minimum bill (${cur})`} type="number" min="0" step="0.01" value={d.min_bill_amount ?? "0"} onChange={(e) => set({ min_bill_amount: e.target.value })} />
            <Input label="Terms (shown to customers)" value={d.terms ?? ""} onChange={(e) => set({ terms: e.target.value })} />
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!d.student_only} onChange={(e) => set({ student_only: e.target.checked })} /> Students only</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!d.stackable} onChange={(e) => set({ stackable: e.target.checked })} /> Can combine with other discounts</label>
            <Button type="submit" className="w-full" loading={save.isPending}>Save discount</Button>
          </form>)}
      </Modal>
      <ConfirmDialog open={!!del} danger title="Delete discount?" message="Past payments keep their recorded discount." confirmLabel="Delete" loading={remove.isPending} onCancel={() => setDel(null)} onConfirm={() => del && remove.mutate(del)} />
    </div>
  );
}
