import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Button, Card, ConfirmDialog, EmptyState, Input, Loading, Modal, PageHeader } from "@/components/ui";
import { api, list } from "@/lib/api";
import { money } from "@/lib/format";
import type { MenuCategory, MenuItem } from "@/types";
import { RestaurantPicker } from "../restaurants/Picker";
import { useMyRestaurants } from "../restaurants/useMyRestaurant";

interface Draft { id?: number; category: number; name: string; description: string; price: string; is_available: boolean; image?: File | null }

export default function MenuManager() {
  const m = useMyRestaurants();
  const bid = m.branch?.id;
  const cats = useQuery({ queryKey: ["cats", bid], enabled: !!bid, queryFn: () => list<MenuCategory>(`/menu/categories/?branch=${bid}`) });
  const items = useQuery({ queryKey: ["items", bid], enabled: !!bid, queryFn: () => list<MenuItem>(`/menu/items/?category__branch=${bid}`) });
  const keys = [["cats", bid], ["items", bid]];
  const [catName, setCatName] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [del, setDel] = useState<MenuItem | null>(null);

  const addCat = useAction(() => api("/menu/categories/", { method: "POST", body: { branch: bid, name: catName } }), { success: "Category added", invalidate: keys, onSuccess: () => setCatName("") });
  const save = useAction(async (d: Draft) => {
    const f = new FormData();
    f.append("category", String(d.category)); f.append("name", d.name); f.append("description", d.description);
    f.append("price", d.price); f.append("is_available", String(d.is_available));
    if (d.image) f.append("image", d.image);
    return api(d.id ? `/menu/items/${d.id}/` : "/menu/items/", { method: d.id ? "PATCH" : "POST", form: f });
  }, { success: "Menu item saved", invalidate: keys, onSuccess: () => setDraft(null) });
  const remove = useAction((i: MenuItem) => api(`/menu/items/${i.id}/`, { method: "DELETE" }), { success: "Item deleted", invalidate: keys, onSuccess: () => setDel(null) });

  if (m.isLoading) return <Loading />;
  const cur = m.branch?.currency ?? "USD";
  return (
    <div className="space-y-6">
      <PageHeader title="Menu" subtitle="Items, prices and photos customers see" />
      <RestaurantPicker m={m} />
      <Card className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="flex-1"><Input label="New category" value={catName} onChange={(e) => setCatName(e.target.value)} placeholder="Starters, Drinks…" /></div>
        <Button disabled={!catName.trim()} loading={addCat.isPending} onClick={() => addCat.mutate(undefined)}>Add category</Button>
      </Card>
      {!cats.data?.length ? <EmptyState title="No categories yet" hint="Create a category, then add items." /> : cats.data.map((c) => (
        <section key={c.id}>
          <div className="mb-2 flex items-center justify-between"><h2 className="text-lg">{c.name}</h2>
            <Button variant="outline" onClick={() => setDraft({ category: c.id, name: "", description: "", price: "", is_available: true })}>+ Add item</Button></div>
          <ul className="grid gap-2 sm:grid-cols-2">
            {items.data?.filter((i) => i.category === c.id).map((i) => (
              <li key={i.id} className="card flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0 flex-1"><p className="truncate font-semibold">{i.name}</p><p className="text-sm text-muted">{money(i.price, cur)}{!i.is_available && " · unavailable"}</p></div>
                <div className="flex gap-1"><Button variant="outline" onClick={() => setDraft({ id: i.id, category: i.category, name: i.name, description: i.description, price: i.price, is_available: i.is_available })}>Edit</Button>
                  <Button variant="danger" onClick={() => setDel(i)}>Delete</Button></div>
              </li>))}
          </ul>
        </section>))}
      <Modal open={!!draft} title={draft?.id ? "Edit item" : "New item"} onClose={() => setDraft(null)}>
        {draft && (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate(draft); }}>
            <Input label="Name" required value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
            <Input label="Description" value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
            <Input label={`Price (${cur})`} type="number" step="0.01" min="0" required value={draft.price} onChange={(e) => setDraft({ ...draft, price: e.target.value })} />
            <Input label="Photo" type="file" accept="image/*" onChange={(e) => setDraft({ ...draft, image: e.target.files?.[0] ?? null })} />
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={draft.is_available} onChange={(e) => setDraft({ ...draft, is_available: e.target.checked })} /> Available</label>
            <Button type="submit" className="w-full" loading={save.isPending}>Save</Button>
          </form>)}
      </Modal>
      <ConfirmDialog open={!!del} danger title="Delete item?" message={`Remove “${del?.name}” from the menu? Existing bills keep their prices.`} confirmLabel="Delete" loading={remove.isPending} onCancel={() => setDel(null)} onConfirm={() => del && remove.mutate(del)} />
    </div>
  );
}
