import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { OfferCard, RestaurantCard } from "@/components/shared";
import { EmptyState, Loading } from "@/components/ui";
import { api, list } from "@/lib/api";
import type { City, Offer, Restaurant } from "@/types";

const CATEGORIES = [["restaurant", "Restaurants"], ["cafe", "Cafes"], ["bar", "Bars"], ["fast_food", "Fast food"]];

export default function Home() {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [picked, setCity] = useState("");
  const cities = useQuery({ queryKey: ["cities"], queryFn: () => api<City[]>("/locations/cities/") });
  const city = picked || cities.data?.[0]?.slug || ""; // first active city from the server, not a hard-coded one
  const offers = useQuery({ queryKey: ["offers", city], enabled: !!city, queryFn: () => api<Offer[]>(`/discounts/offers/?city=${city}`) });
  const places = useQuery({ queryKey: ["restaurants", "home", city], enabled: !!city, queryFn: () => list<Restaurant>(`/restaurants/?branches__city__slug=${city}&ordering=name`) });

  const submit = (e: FormEvent) => { e.preventDefault(); nav(`/restaurants?city=${city}&search=${encodeURIComponent(q)}`); };
  const today = (offers.data ?? []).filter((o) => o.kind !== "student");
  const students = (offers.data ?? []).filter((o) => o.student_only);

  return (
    <div className="space-y-10">
      <section className="rounded-3xl bg-gradient-to-br from-brand-strong to-brand-deep p-6 text-white sm:p-10">
        <h1 className="max-w-xl text-3xl !text-white sm:text-5xl">Eat out. Pay less.</h1>
        <p className="mt-3 max-w-lg text-white/90">Find food joints near you, see the deals, and pay through Fodee to unlock the discount.</p>
        <form onSubmit={submit} className="mt-6 flex max-w-2xl flex-col gap-2 sm:flex-row" role="search">
          <label className="sr-only" htmlFor="city">City</label>
          <select id="city" value={city} onChange={(e) => setCity(e.target.value)} className="input !w-auto text-ink">
            {(cities.data ?? []).map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
          </select>
          <label className="sr-only" htmlFor="q">Search restaurants</label>
          <input id="q" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search restaurants, cuisines…" className="input flex-1 text-ink" />
          <button className="btn bg-navy text-white hover:bg-navy/90">Find food</button>
        </form>
        <div className="mt-4 flex flex-wrap gap-2">
          {CATEGORIES.map(([v, l]) => <Link key={v} to={`/restaurants?category=${v}&city=${city}`} className="rounded-full bg-white/20 px-3 py-1.5 text-sm font-medium hover:bg-white/30">{l}</Link>)}
        </div>
      </section>

      <Section title="Today's offers" to="/offers">
        {offers.isLoading ? <Loading /> : today.length ? <Grid>{today.slice(0, 6).map((o) => <OfferCard key={o.id} o={o} />)}</Grid>
          : <EmptyState title="No offers right now" hint="New deals are added as food joints join Fodee." />}
      </Section>

      {students.length > 0 && (
        <Section title="Student discounts" to="/student-verification" cta="Get verified">
          <Grid>{students.slice(0, 3).map((o) => <OfferCard key={o.id} o={o} />)}</Grid>
        </Section>
      )}

      <Section title="Popular food joints" to="/restaurants">
        {places.isLoading ? <Loading /> : places.data?.length ? <Grid>{places.data.slice(0, 6).map((r) => <RestaurantCard key={r.id} r={r} />)}</Grid>
          : <EmptyState title="Food joints are joining soon" hint="We're onboarding the first Phoenix spots." />}
      </Section>
    </div>
  );
}

const Grid = ({ children }: { children: React.ReactNode }) => <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{children}</div>;
const Section = ({ title, to, cta = "See all", children }: { title: string; to: string; cta?: string; children: React.ReactNode }) => (
  <section>
    <div className="mb-3 flex items-end justify-between"><h2 className="text-xl sm:text-2xl">{title}</h2><Link to={to} className="text-sm font-semibold text-brand-strong">{cta} →</Link></div>
    {children}
  </section>
);
