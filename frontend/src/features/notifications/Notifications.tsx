import { useQuery } from "@tanstack/react-query";
import { useAction } from "@/components/shared";
import { Button, Card, EmptyState, ErrorState, Loading, PageHeader } from "@/components/ui";
import { api, list } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useAuth } from "@/store/auth";

interface N { id: number; title: string; body: string; is_read: boolean; created_at: string }

export function useUnreadCount() {
  const user = useAuth((s) => s.user);
  const q = useQuery({ enabled: !!user, queryKey: ["notifications"], queryFn: () => list<N>("/notifications/?ordering=-created_at"), refetchInterval: 60_000 });
  return { items: q.data ?? [], unread: (q.data ?? []).filter((n) => !n.is_read).length, query: q };
}

export default function Notifications() {
  const { items, query } = useUnreadCount();
  const read = useAction((n: N) => api(`/notifications/${n.id}/`, { method: "PATCH", body: { is_read: true } }), { invalidate: [["notifications"]] });
  const all = useAction(() => api("/notifications/mark_all_read/", { method: "POST" }), { invalidate: [["notifications"]] });
  if (query.isLoading) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  return (
    <div className="mx-auto max-w-2xl space-y-3">
      <PageHeader title="Notifications" action={items.some((n) => !n.is_read) ? <Button variant="outline" onClick={() => all.mutate(undefined)}>Mark all read</Button> : undefined} />
      {items.length === 0 ? <EmptyState title="You're all caught up" /> : items.map((n) => (
        <Card key={n.id} className={n.is_read ? "opacity-70" : "border-brand/40"}>
          <div className="flex items-start justify-between gap-3">
            <div><p className="font-semibold">{n.title}</p><p className="text-sm text-muted">{n.body}</p><p className="mt-1 text-xs text-muted">{formatDate(n.created_at)}</p></div>
            {!n.is_read && <Button variant="outline" onClick={() => read.mutate(n)}>Mark read</Button>}
          </div>
        </Card>))}
    </div>
  );
}
