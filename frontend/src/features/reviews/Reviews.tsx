import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Button, Modal } from "@/components/ui";
import { api, list } from "@/lib/api";
import { formatDate } from "@/lib/format";

export interface Review { id: number; restaurant: number; bill: number; rating: number; comment: string; author: string; created_at: string }

export function Stars({ value, onChange, size = "text-xl" }: { value: number; onChange?: (n: number) => void; size?: string }) {
  return (
    <span className={`inline-flex ${size}`} role={onChange ? "radiogroup" : "img"} aria-label={`${value} out of 5 stars`}>
      {[1, 2, 3, 4, 5].map((n) => onChange ? (
        <button key={n} type="button" role="radio" aria-checked={value === n} aria-label={`${n} star${n > 1 ? "s" : ""}`} onClick={() => onChange(n)}
          className={`min-h-[40px] min-w-[36px] ${n <= value ? "text-amber-500" : "text-gray-300"}`}>★</button>
      ) : <span key={n} className={n <= value ? "text-amber-500" : "text-gray-300"} aria-hidden>★</span>)}
    </span>
  );
}

export function ReviewList({ restaurantId }: { restaurantId: number }) {
  const q = useQuery({ queryKey: ["reviews", restaurantId], queryFn: () => list<Review>(`/reviews/?restaurant=${restaurantId}&ordering=-created_at`) });
  const rows = q.data ?? [];
  if (!rows.length) return <p className="text-muted">No reviews yet. Paid diners can leave the first one.</p>;
  const avg = rows.reduce((s, r) => s + r.rating, 0) / rows.length;
  return (
    <div className="space-y-3">
      <p className="flex items-center gap-2"><Stars value={Math.round(avg)} /> <b>{avg.toFixed(1)}</b> <span className="text-muted">({rows.length})</span></p>
      <ul className="grid gap-3 sm:grid-cols-2">
        {rows.slice(0, 6).map((r) => (
          <li key={r.id} className="card"><Stars value={r.rating} size="text-base" /><p className="mt-1">{r.comment || "—"}</p><p className="mt-1 text-xs text-muted">{r.author} · {formatDate(r.created_at)}</p></li>
        ))}
      </ul>
    </div>
  );
}

export function ReviewDialog({ billId, open, onClose }: { billId: number; open: boolean; onClose: () => void }) {
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const save = useAction(() => api("/reviews/", { method: "POST", body: { bill: billId, rating, comment } }),
    { success: "Thanks for your review!", invalidate: [["reviews"]], onSuccess: onClose });
  return (
    <Modal open={open} title="Rate your visit" onClose={onClose}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined); }}>
        <Stars value={rating} onChange={setRating} size="text-3xl" />
        <label className="block"><span className="label">Comment (optional)</span><textarea className="input" rows={3} maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} /></label>
        <Button type="submit" className="w-full" loading={save.isPending}>Submit review</Button>
      </form>
    </Modal>
  );
}
