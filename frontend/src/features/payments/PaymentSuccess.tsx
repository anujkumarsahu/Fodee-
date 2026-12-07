import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useAction } from "@/components/shared";
import { Badge, Button, Card, ErrorState, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import { canContinue, continueCheckout } from "@/lib/checkout";
import { money } from "@/lib/format";
import type { Payment } from "@/types";

const DEV = import.meta.env.DEV || import.meta.env.VITE_ENABLE_SIMULATOR === "true"; // demo builds only; backend must also enable the simulator

export default function PaymentSuccess() {
  const id = useSearchParams()[0].get("payment");
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["payment", id], queryFn: () => api<Payment>(`/payments/${id}/`),
    refetchInterval: (query) => (query.state.data?.status === "pending" || query.state.data?.status === "processing" ? 2500 : false),
  });
  const sim = useAction((outcome: string) => api(`/payments/${id}/simulate/`, { method: "POST", body: { outcome } }),
    { onSuccess: () => qc.invalidateQueries({ queryKey: ["payment", id] }) });

  const confirmed = q.data ? ["successful", "partially_refunded", "refunded"].includes(q.data.status) : false;
  useEffect(() => { if (confirmed) qc.invalidateQueries({ queryKey: ["notifications"] }); }, [confirmed, qc]); // refresh the bell
  if (q.isLoading) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} />;
  const p = q.data!;
  const ok = ["successful", "partially_refunded", "refunded"].includes(p.status);
  return (
    <div className="mx-auto max-w-md text-center">
      <Card className="space-y-3">
        <div className="text-5xl" aria-hidden>{ok ? "✅" : p.status === "failed" ? "❌" : "⏳"}</div>
        <h1 className="text-2xl">{ok ? "Payment confirmed" : p.status === "failed" ? "Payment failed" : "Waiting for confirmation…"}</h1>
        <p className="text-muted">{p.restaurant} · {p.bill_number}</p>
        <p className="font-display text-3xl text-navy">{money(p.amount, p.currency)}</p>
        {Number(p.discount_total) > 0 && <p className="text-success-ink">You saved {money(p.discount_total, p.currency)}</p>}
        <Badge value={p.status} />
        {!ok && p.status !== "failed" && <p className="text-sm text-muted">Your payment is confirmed only when the payment provider tells us it succeeded.</p>}
        {canContinue(p) && (
          <Button onClick={() => void continueCheckout(p, () => qc.invalidateQueries({ queryKey: ["payment", id] }))}>Continue to secure payment</Button>
        )}
        {DEV && p.provider === "mock" && p.status === "pending" && (
          <div className="rounded-xl border border-dashed border-line p-3 text-sm">
            <p className="mb-2 font-semibold">Dev simulator (mock gateway)</p>
            <div className="flex gap-2"><Button onClick={() => sim.mutate("succeeded")} loading={sim.isPending}>Simulate success</Button><Button variant="outline" onClick={() => sim.mutate("failed")}>Simulate failure</Button></div>
          </div>
        )}
        <Link to="/my-payments" className="block font-semibold text-brand-strong">View my payments →</Link>
      </Card>
    </div>
  );
}
