import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, Card, DataTable, Input, Loading, PageHeader, Select } from "@/components/ui";
import { api, list } from "@/lib/api";
import { titleCase } from "@/lib/format";
import type { Restaurant } from "@/types";

interface Campaign { id: number; restaurant: number; title: string; platform: string; segment: string; status: string; published_url: string }
interface Asset { id: number; restaurant: number; kind: string; title: string; url: string }
interface Post { id: number; title: string; status: string; restaurant_name: string | null }
const PLATFORMS = ["tiktok", "instagram", "youtube", "flyer", "blog", "other"];

/** Free marketing for food joints: promo media, social campaigns (TikTok/Instagram/YouTube), flyers (general + ASU) and blog posts. */
export default function MarketingManager() {
  const rest = useQuery({ queryKey: ["admin-restaurants", ""], queryFn: () => list<Restaurant>("/restaurants/?ordering=name") });
  const camps = useQuery({ queryKey: ["campaigns"], queryFn: () => list<Campaign>("/marketing/campaigns/") });
  const assets = useQuery({ queryKey: ["assets"], queryFn: () => list<Asset>("/marketing/media/") });
  const posts = useQuery({ queryKey: ["blog"], queryFn: () => list<Post>("/marketing/blog/") });
  const [c, setC] = useState({ restaurant: "", title: "", platform: "instagram", segment: "general" });
  const [a, setA] = useState({ restaurant: "", kind: "video", title: "", url: "" });
  const [p, setP] = useState({ title: "", content: "", restaurant: "" });
  const addC = useAction(() => api("/marketing/campaigns/", { method: "POST", body: { ...c, restaurant: Number(c.restaurant) } }), { success: "Campaign added", invalidate: [["campaigns"]] });
  const addA = useAction(() => api("/marketing/media/", { method: "POST", body: { ...a, restaurant: Number(a.restaurant) } }), { success: "Media added", invalidate: [["assets"]] });
  const addP = useAction(() => api("/marketing/blog/", { method: "POST", body: { ...p, restaurant: p.restaurant ? Number(p.restaurant) : null, status: "draft" } }), { success: "Draft saved", invalidate: [["blog"]], onSuccess: () => setP({ title: "", content: "", restaurant: "" }) });
  const setStatus = useAction((x: { id: number; status: string; url?: string }) => api(`/marketing/campaigns/${x.id}/`, { method: "PATCH", body: { status: x.status, ...(x.url ? { published_url: x.url } : {}) } }), { invalidate: [["campaigns"]] });
  if (camps.isLoading) return <Loading />;
  const RSel = ({ v, on }: { v: string; on: (s: string) => void }) => <Select label="Food joint" required value={v} onChange={(e) => on(e.target.value)}><option value="">Select…</option>{rest.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</Select>;
  const rn = (id: number) => rest.data?.find((r) => r.id === id)?.name ?? `#${id}`;

  return (
    <div className="space-y-8">
      <PageHeader title="Marketing" subtitle="Promo media, social posts, flyers and food blogging" />
      <section className="space-y-3"><h2 className="text-lg">Promo photos & videos</h2>
        <Card><form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); addA.mutate(undefined); }}>
          <RSel v={a.restaurant} on={(s) => setA({ ...a, restaurant: s })} />
          <Select label="Kind" value={a.kind} onChange={(e) => setA({ ...a, kind: e.target.value })}><option value="photo">Photo</option><option value="video">Video</option></Select>
          <Input label="Title" required value={a.title} onChange={(e) => setA({ ...a, title: e.target.value })} /><Input label="Link (Drive/YouTube/etc.)" type="url" required value={a.url} onChange={(e) => setA({ ...a, url: e.target.value })} />
          <Button type="submit" className="sm:col-span-2" loading={addA.isPending}>Add media</Button></form></Card>
        <DataTable rows={assets.data ?? []} columns={[{ header: "Food joint", cell: (x) => rn(x.restaurant) }, { header: "Title", cell: (x) => x.title }, { header: "Kind", cell: (x) => titleCase(x.kind) }, { header: "Link", cell: (x) => <a className="text-brand-strong underline" href={x.url} target="_blank" rel="noreferrer noopener">Open</a> }]} />
      </section>
      <section className="space-y-3"><h2 className="text-lg">Campaigns (TikTok · Instagram · YouTube · flyers)</h2>
        <Card><form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); addC.mutate(undefined); }}>
          <RSel v={c.restaurant} on={(s) => setC({ ...c, restaurant: s })} />
          <Input label="Title" required value={c.title} onChange={(e) => setC({ ...c, title: e.target.value })} />
          <Select label="Platform" value={c.platform} onChange={(e) => setC({ ...c, platform: e.target.value })}>{PLATFORMS.map((x) => <option key={x} value={x}>{titleCase(x)}</option>)}</Select>
          <Select label="Audience" value={c.segment} onChange={(e) => setC({ ...c, segment: e.target.value })}><option value="general">General database</option><option value="asu">ASU students</option></Select>
          <Button type="submit" className="sm:col-span-2" loading={addC.isPending}>Add campaign</Button></form></Card>
        <DataTable rows={camps.data ?? []} columns={[{ header: "Food joint", cell: (x) => rn(x.restaurant) }, { header: "Title", cell: (x) => x.title }, { header: "Platform", cell: (x) => titleCase(x.platform) }, { header: "Audience", cell: (x) => x.segment.toUpperCase() }, { header: "Status", cell: (x) => <Badge value={x.status} /> },
          { header: "", cell: (x) => x.status !== "published" ? <Button variant="outline" onClick={() => { const url = window.prompt("Published URL"); if (url) setStatus.mutate({ id: x.id, status: "published", url }); }}>Mark published</Button> : null }]} />
      </section>
      <section className="space-y-3"><h2 className="text-lg">Food blog</h2>
        <Card><form className="space-y-3" onSubmit={(e) => { e.preventDefault(); addP.mutate(undefined); }}>
          <Input label="Title" required value={p.title} onChange={(e) => setP({ ...p, title: e.target.value })} />
          <label className="block"><span className="label">Content</span><textarea required rows={5} className="input" value={p.content} onChange={(e) => setP({ ...p, content: e.target.value })} /></label>
          <Button type="submit" loading={addP.isPending}>Save draft</Button></form></Card>
        <DataTable rows={posts.data ?? []} columns={[{ header: "Title", cell: (x) => x.title }, { header: "Food joint", cell: (x) => x.restaurant_name ?? "—" }, { header: "Status", cell: (x) => <Badge value={x.status} /> }]} />
      </section>
    </div>
  );
}
