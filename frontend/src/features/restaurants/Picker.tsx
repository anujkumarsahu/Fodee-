import { Select } from "@/components/ui";
import type { useMyRestaurants } from "./useMyRestaurant";

export function RestaurantPicker({ m }: { m: ReturnType<typeof useMyRestaurants> }) {
  if (m.restaurants.length <= 1 && (m.restaurant?.branches.length ?? 0) <= 1) return null;
  return (
    <div className="mb-4 grid gap-3 sm:grid-cols-2">
      {m.restaurants.length > 1 && (
        <Select label="Restaurant" value={m.restaurant?.id} onChange={(e) => m.setRid(Number(e.target.value))}>
          {m.restaurants.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </Select>)}
      {(m.restaurant?.branches.length ?? 0) > 1 && (
        <Select label="Branch" value={m.branch?.id} onChange={(e) => m.setBid(Number(e.target.value))}>
          {m.restaurant!.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </Select>)}
    </div>
  );
}
