import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, DataTable, Input, Loading, Modal, PageHeader } from "@/components/ui";
import { api, list } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { StudentVerification } from "@/types";

export default function AdminStudents() {
  const q = useQuery({ queryKey: ["sv-admin"], queryFn: () => list<StudentVerification>("/students/verifications/?ordering=-submitted_at") });
  const [rej, setRej] = useState<{ v: StudentVerification; reason: string } | null>(null);
  const approve = useAction((v: StudentVerification) => api(`/students/verifications/${v.id}/approve/`, { method: "POST", body: { valid_years: 1 } }), { success: "Approved", invalidate: [["sv-admin"]] });
  const reject = useAction((x: { v: StudentVerification; reason: string }) => api(`/students/verifications/${x.v.id}/reject/`, { method: "POST", body: { reason: x.reason } }), { success: "Rejected", invalidate: [["sv-admin"]], onSuccess: () => setRej(null) });
  if (q.isLoading) return <Loading />;
  return (
    <div>
      <PageHeader title="Student verifications" />
      <DataTable rows={q.data ?? []} columns={[
        { header: "Submitted", cell: (v) => formatDate(v.submitted_at) },
        { header: "Applicant", cell: (v) => <div><p>{v.user_full_name}</p><p className="text-xs text-muted">{v.user_email}</p></div> },
        { header: "School", cell: (v) => v.institution },
        { header: "Method", cell: (v) => v.method.replace("_", " ") },
        { header: "Proof", cell: (v) => v.method === "university_email" ? v.university_email || "—" : v.student_id_reference || "—" },
        { header: "Status", cell: (v) => <Badge value={v.status} /> },
        { header: "", cell: (v) => v.status === "pending" ? <div className="flex gap-1"><Button variant="success" onClick={() => approve.mutate(v)}>Approve</Button><Button variant="outline" onClick={() => setRej({ v, reason: "" })}>Reject</Button></div> : null }]} />
      <Modal open={!!rej} title="Reject verification" onClose={() => setRej(null)}>
        {rej && <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); reject.mutate(rej); }}>
          <Input label="Reason (required)" required value={rej.reason} onChange={(e) => setRej({ ...rej, reason: e.target.value })} /><Button type="submit" variant="danger" className="w-full">Reject</Button></form>}
      </Modal>
    </div>
  );
}
