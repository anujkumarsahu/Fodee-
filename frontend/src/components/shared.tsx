import { useRef } from "react";
import { useMutation, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Badge, Card, toast } from "@/components/ui";
import { days, discountLabel, money, timeRange, titleCase } from "@/lib/format";
import type { Bill, Offer, Restaurant } from "@/types";

/** Mutation that toasts the outcome and refreshes the listed queries. */
class DoubleSubmit extends Error {}

export function useAction<TVars, TRes = unknown>(fn: (v: TVars) => Promise<TRes>, opts: { success?: string; invalidate?: QueryKey[]; onSuccess?: (r: TRes) => void } = {}) {
  const qc = useQueryClient();
  const busy = useRef(false); // synchronous guard: a double-click can never send the same action twice
  return useMutation({
    mutationFn: async (v: TVars) => {
      if (busy.current) throw new DoubleSubmit();
      busy.current = true;
      try { return await fn(v); } finally { busy.current = false; }
    },
    onSuccess: (r) => {
      if (opts.success) toast.success(opts.success);
      opts.invalidate?.forEach((k) => qc.invalidateQueries({ queryKey: k }));
      opts.onSuccess?.(r);
    },
    onError: (e: unknown) => e instanceof DoubleSubmit ? undefined : toast.error(e instanceof Error ? e.message : "Something went wrong."),
  });
}

export function RestaurantCard({ r }: { r: Restaurant }) {
  const city = r.branches[0]?.city_slug;
  return (
    <Link to={`/restaurants/${r.slug}`} className="card block transition hover:-translate-y-0.5 hover:shadow-md">
      <div className="mb-3 grid h-28 place-items-center rounded-xl bg-gradient-to-br from-brand/15 to-accent/30 font-display text-4xl text-brand-strong" aria-hidden>
        {r.name.charAt(0)}
      </div>
      <h3 className="text-lg">{r.name}</h3>
      <p className="mt-0.5 text-sm text-muted">{[titleCase(r.category), r.cuisine, city && titleCase(city)].filter(Boolean).join(" · ")}</p>
      {r.branches[0] && <p className="mt-1 truncate text-sm text-muted">{r.branches[0].address}</p>}
    </Link>
  );
}

export function OfferCard({ o }: { o: Offer }) {
  return (
    <Card className="flex flex-col gap-2">
      <div className="flex items-start justify-between gap-2">
        <Badge value={o.kind} tone="bg-accent/30 text-navy" />
        {o.student_only && <Badge value="students" tone="bg-info/10 text-info" />}
      </div>
      <p className="font-display text-2xl text-brand-strong">{discountLabel(o.value_type, o.value, o.currency)}</p>
      <Link to={`/restaurants/${o.restaurant.slug}`} className="font-semibold text-navy hover:underline">{o.restaurant.name}</Link>
      <p className="text-sm text-muted">{o.name}</p>
      <p className="text-sm">{days(o.days_of_week)} · {timeRange(o.start_time, o.end_time)}</p>
      {Number(o.min_bill_amount) > 0 && <p className="text-xs text-muted">Min. bill {money(o.min_bill_amount, o.currency)}</p>}
      {o.terms && <p className="text-xs text-muted">{o.terms}</p>}
    </Card>
  );
}

/** Shows what the backend calculated. The frontend only displays it. */
export function BillBreakdown({ bill }: { bill: Bill }) {
  const m = (v: string) => money(v, bill.currency);
  const priced = bill.status !== "open";
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div><p className="text-sm text-muted">{bill.restaurant_name} · {bill.branch_name}</p><p className="font-display text-lg text-navy">{bill.bill_number}</p></div>
        <Badge value={bill.status} />
      </div>
      <ul className="divide-y divide-line rounded-xl border border-line text-sm">
        {bill.items.map((i) => (
          <li key={i.id} className="flex justify-between gap-3 px-3 py-2"><span>{i.quantity} × {i.name}</span><span>{m(i.line_total)}</span></li>
        ))}
      </ul>
      <dl className="space-y-1.5 text-sm">
        <Row label="Food subtotal" value={m(bill.subtotal)} />
        {bill.discounts.map((d) => <Row key={d.sequence} label={`${d.rule_name}`} value={`− ${m(d.amount)}`} tone="text-success-ink" />)}
        {priced && Number(bill.discount_total) === 0 && <Row label="Discounts" value="None available now" tone="text-muted" />}
        {priced && <Row label={`Tax (${Number(bill.tax_rate_percent)}%)`} value={m(bill.tax_total)} />}
        <div className="flex justify-between border-t border-line pt-2 text-base font-bold text-navy"><dt>{priced ? "Total to pay" : "Bill total (before discounts)"}</dt><dd>{m(priced ? bill.total_payable : bill.subtotal)}</dd></div>
      </dl>
    </div>
  );
}
const Row = ({ label, value, tone = "" }: { label: string; value: string; tone?: string }) => (
  <div className={`flex justify-between ${tone}`}><dt>{label}</dt><dd>{value}</dd></div>
);
