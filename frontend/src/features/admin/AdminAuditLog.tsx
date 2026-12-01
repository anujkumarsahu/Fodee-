import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { DataTable, Input, Loading, PageHeader } from "@/components/ui";
import { list } from "@/lib/api";
import { formatDate } from "@/lib/format";

interface Log { id: number; actor_email: string | null; action: string; entity_type: string; entity_id: string; changes: unknown; created_at: string }

export default function AdminAuditLog() {
  const [action, setAction] = useState("");
  const q = useQuery({ queryKey: ["audit", action], queryFn: () => list<Log>(`/admin/audit-logs/?ordering=-created_at${action ? `&action=${encodeURIComponent(action)}` : ""}`) });
  return (
    <div className="space-y-4">
      <PageHeader title="Audit log" subtitle="Who changed what, and when. Read-only." />
      <div className="max-w-xs"><Input label="Filter by action" placeholder="e.g. restaurant.approved" value={action} onChange={(e) => setAction(e.target.value)} /></div>
      {q.isLoading ? <Loading /> : <DataTable rows={q.data!} columns={[
        { header: "When", cell: (l) => formatDate(l.created_at) }, { header: "Who", cell: (l) => l.actor_email ?? "system" },
        { header: "Action", cell: (l) => <code className="text-xs">{l.action}</code> }, { header: "Record", cell: (l) => `${l.entity_type} #${l.entity_id}` },
        { header: "Details", cell: (l) => <span className="break-all text-xs text-muted">{l.changes ? JSON.stringify(l.changes).slice(0, 120) : "—"}</span> }]} />}
    </div>
  );
}
