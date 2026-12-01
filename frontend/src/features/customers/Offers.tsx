import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { OfferCard } from "@/components/shared";
import { EmptyState, ErrorState, Loading, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import type { Offer } from "@/types";

const TABS = [["", "All"], ["weekday", "Weekdays"], ["happy_hour", "Happy hours"], ["student", "Students"], ["weekend", "Weekends"], ["campaign", "Specials"]];

export default function Offers() {
  const [kind, setKind] = useState("");
  const q = useQuery({ queryKey: ["offers", "all", kind], queryFn: () => api<Offer[]>(`/discounts/offers/${kind ? `?kind=${kind}` : ""}`) });
  return (
    <div>
      <PageHeader title="Offers" subtitle="Every deal is applied automatically when you pay through Fodee" />
      <div role="tablist" aria-label="Offer type" className="mb-5 flex gap-2 overflow-x-auto pb-1">
        {TABS.map(([v, l]) => (
          <button key={v} role="tab" aria-selected={kind === v} onClick={() => setKind(v)}
            className={`whitespace-nowrap rounded-full px-4 py-2 text-sm font-semibold ${kind === v ? "bg-brand-strong text-white" : "bg-white text-ink border border-line"}`}>{l}</button>
        ))}
      </div>
      {q.isLoading ? <Loading /> : q.isError ? <ErrorState error={q.error} retry={() => q.refetch()} />
        : q.data!.length === 0 ? <EmptyState title="No offers in this category yet" />
        : <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{q.data!.map((o) => <OfferCard key={o.id} o={o} />)}</div>}
    </div>
  );
}
