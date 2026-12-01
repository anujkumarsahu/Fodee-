import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { RestaurantCard } from "@/components/shared";
import { CardGridSkeleton } from "@/components/Skeleton";
import { EmptyState, ErrorState, Input, PageHeader, Select } from "@/components/ui";
import { useDebounced, useTitle } from "@/lib/hooks";
import { api, list } from "@/lib/api";
import type { City, Restaurant } from "@/types";

const CATEGORIES = [["", "All types"], ["restaurant", "Restaurants"], ["cafe", "Cafes"], ["bar", "Bars"], ["fast_food", "Fast food"], ["other", "Other"]];

export default function Restaurants() {
  const [params, setParams] = useSearchParams();
  const city = params.get("city") ?? "";
  const category = params.get("category") ?? "";
  const search = params.get("search") ?? "";
  useTitle("Find food");
  const [text, setText] = useState(search);
  const debounced = useDebounced(text);
  useEffect(() => { if (debounced !== search) set("search", debounced); }, [debounced]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: string, v: string) => { const p = new URLSearchParams(params); if (v) p.set(k, v); else p.delete(k); setParams(p, { replace: true }); };

  const cities = useQuery({ queryKey: ["cities"], queryFn: () => api<City[]>("/locations/cities/") });
  const qs = new URLSearchParams({ ordering: "name" });
  if (city) qs.set("branches__city__slug", city);
  if (category) qs.set("category", category);
  if (search) qs.set("search", search);
  const q = useQuery({ queryKey: ["restaurants", qs.toString()], queryFn: () => list<Restaurant>(`/restaurants/?${qs}`) });

  return (
    <div>
      <PageHeader title="Find food" subtitle="Participating restaurants, cafes and bars" />
      <div className="mb-6 grid gap-3 sm:grid-cols-3">
        <Input label="Search" value={text} placeholder="Name or cuisine" onChange={(e) => setText(e.target.value)} />
        <Select label="City" value={city} onChange={(e) => set("city", e.target.value)}>
          <option value="">All cities</option>
          {cities.data?.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
        </Select>
        <Select label="Type" value={category} onChange={(e) => set("category", e.target.value)}>
          {CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </Select>
      </div>
      {q.isLoading ? <CardGridSkeleton /> : q.isError ? <ErrorState error={q.error} retry={() => q.refetch()} />
        : q.data!.length === 0 ? <EmptyState title="No food joints match" hint="Try a different search or city." />
        : <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{q.data!.map((r) => <RestaurantCard key={r.id} r={r} />)}</div>}
    </div>
  );
}
