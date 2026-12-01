import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Badge, Card, EmptyState, ErrorState, Loading, Select } from "@/components/ui";
import { days, discountLabel, money, timeRange, titleCase } from "@/lib/format";
import { api, list } from "@/lib/api";
import { ReviewList } from "@/features/reviews/Reviews";
import type { DiscountRule, MenuCategory, MenuItem, Restaurant } from "@/types";

export default function RestaurantDetail() {
  const { slug } = useParams();
  const r = useQuery({ queryKey: ["restaurant", slug], queryFn: () => api<Restaurant>(`/restaurants/${slug}/?scope=public`) });
  const [branchId, setBranchId] = useState<number | null>(null);
  const branch = r.data?.branches.find((b) => b.id === branchId) ?? r.data?.branches[0];

  const cats = useQuery({ enabled: !!branch, queryKey: ["cats", branch?.id], queryFn: () => list<MenuCategory>(`/menu/categories/?branch=${branch!.id}`) });
  const items = useQuery({ enabled: !!branch, queryKey: ["items", branch?.id], queryFn: () => list<MenuItem>(`/menu/items/?category__branch=${branch!.id}`) });
  const rules = useQuery({ enabled: !!branch, queryKey: ["rules", branch?.id], queryFn: () => list<DiscountRule>(`/discounts/rules/?branch=${branch!.id}&scope=public`) });

  if (r.isLoading) return <Loading />;
  if (r.isError) return <ErrorState error={r.error} retry={() => r.refetch()} />;
  const data = r.data!;
  const currency = branch?.currency ?? "USD";

  return (
    <div className="space-y-8">
      <div className="rounded-3xl bg-gradient-to-br from-navy to-navy/80 p-6 text-white sm:p-8">
        <Badge value={data.category} tone="bg-white/20 text-white" />
        <h1 className="mt-2 text-3xl !text-white sm:text-4xl">{data.name}</h1>
        {data.cuisine && <p className="mt-1 text-white/80">{data.cuisine}</p>}
        {data.description && <p className="mt-3 max-w-2xl text-white/90">{data.description}</p>}
        {branch && <p className="mt-3 text-sm text-white/80">📍 {branch.address}{branch.phone && ` · ${branch.phone}`}</p>}
        {data.branches.length > 1 && (
          <div className="mt-4 max-w-xs text-ink">
            <Select label="Branch" value={branch?.id} onChange={(e) => setBranchId(Number(e.target.value))}>
              {data.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </Select>
          </div>
        )}
      </div>

      <section>
        <h2 className="mb-3 text-xl">Offers here</h2>
        {rules.data?.length ? (
          <div className="grid gap-3 sm:grid-cols-2">
            {rules.data.map((o) => (
              <Card key={o.id}>
                <div className="flex items-center justify-between"><p className="font-display text-xl text-brand-strong">{discountLabel(o.value_type, o.value, currency)}</p>{o.student_only && <Badge value="students" tone="bg-info/10 text-info" />}</div>
                <p className="font-medium">{o.name} <span className="text-muted">· {titleCase(o.kind)}</span></p>
                <p className="text-sm text-muted">{days(o.days_of_week)} · {timeRange(o.start_time, o.end_time)}</p>
                {o.terms && <p className="mt-1 text-xs text-muted">{o.terms}</p>}
              </Card>
            ))}
          </div>
        ) : <p className="text-muted">No offers listed right now.</p>}
        <p className="mt-3 text-sm text-muted">Discounts apply when you pay through Fodee. <Link to="/dining" className="font-semibold text-brand-strong">Pay a bill →</Link></p>
      </section>

      <section>
        <h2 className="mb-3 text-xl">Reviews</h2>
        <ReviewList restaurantId={data.id} />
      </section>

      <section>
        <h2 className="mb-3 text-xl">Menu</h2>
        {cats.isLoading || items.isLoading ? <Loading /> : !items.data?.length ? <EmptyState title="Menu coming soon" /> : (
          <div className="space-y-6">
            {cats.data!.map((c) => {
              const rows = items.data!.filter((i) => i.category === c.id);
              return rows.length === 0 ? null : (
                <div key={c.id}>
                  <h3 className="mb-2 text-lg">{c.name}</h3>
                  <ul className="grid gap-3 sm:grid-cols-2">
                    {rows.map((i) => (
                      <li key={i.id} className="card flex gap-3">
                        {i.image ? <img src={i.image} alt={i.name} loading="lazy" className="h-20 w-20 shrink-0 rounded-xl object-cover" />
                          : <div aria-hidden className="grid h-20 w-20 shrink-0 place-items-center rounded-xl bg-accent/30 font-display text-2xl text-brand-strong">{i.name.charAt(0)}</div>}
                        <div className="min-w-0 flex-1">
                          <div className="flex justify-between gap-2"><p className="font-semibold">{i.name}</p><p className="font-semibold text-navy">{money(i.price, currency)}</p></div>
                          {i.description && <p className="mt-0.5 line-clamp-2 text-sm text-muted">{i.description}</p>}
                          {!i.is_available && <Badge value="unavailable" tone="bg-gray-100 text-muted" />}
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
