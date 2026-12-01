import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useAction } from "@/components/shared";
import { Badge, Button, Card, Input, Loading, PageHeader, Select } from "@/components/ui";
import { api, list } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { isStudentVerificationActive, isStudentVerificationExpired } from "@/lib/studentVerification";
import type { StudentVerification as SV } from "@/types";

export default function StudentVerification() {
  const q = useQuery({ queryKey: ["sv"], queryFn: () => list<SV>("/students/verifications/") });
  const [method, setMethod] = useState("university_email");
  const [institution, setInstitution] = useState("");
  const [email, setEmail] = useState("");
  const [sid, setSid] = useState("");
  const submit = useAction(() => api("/students/verifications/", { method: "POST", body: {
    method, institution, university_email: method === "university_email" ? email : "", student_id_reference: method === "student_id" ? sid : "" } }),
    { success: "Submitted. We'll review it shortly.", invalidate: [["sv"]] });
  const pending = q.data?.some((v) => v.status === "pending");
  const approved = q.data?.find((v) => isStudentVerificationActive(v));
  const expired = !approved ? q.data?.find((v) => isStudentVerificationExpired(v)) : undefined;

  return (
    <div className="mx-auto max-w-xl space-y-4">
      <PageHeader title="Student verification" subtitle="Verified students unlock extra discounts at participating food joints." />
      {approved && <Card className="border-success/40 bg-success/5"><p className="font-semibold text-success-ink">You're a verified student 🎓</p><p className="text-sm text-muted">Valid until {approved.expires_at ? formatDate(approved.expires_at) : "—"}</p></Card>}
      {expired && !pending && <Card className="border-warning/40 bg-warning/5"><p className="font-semibold">Your student verification has expired</p><p className="text-sm text-muted">Expired {expired.expires_at ? formatDate(expired.expires_at) : "—"}. Submit updated details to restore student discounts.</p></Card>}
      {q.isError && <p role="alert" className="field-error">{q.error instanceof Error ? q.error.message : "Could not load verification status."}</p>}
      {q.isSuccess && !approved && !pending && (
        <Card>
          <form className="space-y-3" onSubmit={(e: FormEvent) => { e.preventDefault(); submit.mutate(undefined); }}>
            <Select label="Method" value={method} onChange={(e) => setMethod(e.target.value)}>
              <option value="university_email">University email (.edu)</option><option value="student_id">Student ID</option>
            </Select>
            <Input label="School / university" required value={institution} onChange={(e) => setInstitution(e.target.value)} />
            {method === "university_email" ? <Input label="University email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
              : <Input label="Student ID number" required value={sid} onChange={(e) => setSid(e.target.value)} />}
            <Button type="submit" className="w-full" loading={submit.isPending}>Submit for review</Button>
          </form>
        </Card>
      )}
      {pending && <Card><p>Your verification is <b>pending review</b>.</p></Card>}
      {q.isLoading ? <Loading /> : q.data?.map((v) => (
        <Card key={v.id} className="flex items-center justify-between"><div><p className="font-medium">{v.institution}</p><p className="text-xs text-muted">{formatDate(v.submitted_at)}{v.rejection_reason && ` · ${v.rejection_reason}`}</p></div><Badge value={v.status} /></Card>
      ))}
    </div>
  );
}
