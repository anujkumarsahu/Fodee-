import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { list } from "@/lib/api";
import type { Branch, Restaurant } from "@/types";

/** Restaurants the signed-in owner/staff/admin may manage, plus a selected branch. */
export function useMyRestaurants() {
  const q = useQuery({ queryKey: ["my-restaurants"], queryFn: () => list<Restaurant>("/restaurants/?ordering=name") });
  const [rid, setRid] = useState<number | null>(null);
  const [bid, setBid] = useState<number | null>(null);
  const restaurant = q.data?.find((r) => r.id === rid) ?? q.data?.[0];
  const branch: Branch | undefined = restaurant?.branches.find((b) => b.id === bid) ?? restaurant?.branches[0];
  return { ...q, restaurants: q.data ?? [], restaurant, branch, setRid: (n: number) => { setRid(n); setBid(null); }, setBid };
}
