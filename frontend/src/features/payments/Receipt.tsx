import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { Button, Card, ErrorState, Loading, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, money } from "@/lib/format";

interface Receipt {
  receipt_number: string; issued_at: string; document_type: string; notice: string;
  issuer: { name: string; role: string }; seller: { restaurant: string; legal_name: string; branch: string; address: string };
  bill: { bill_number: string; currency: string; items: { name: string; quantity: number; unit_price: string; line_total: string }[]; discounts: { name: string; amount: string }[]; subtotal: string; discount_total: string; tax_rate_percent: string; tax_total: string; total_payable: string };
  payment: { provider_reference: string; amount: string; refunded_amount: string; status: string };
}

export default function ReceiptPage() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ["receipt", id], queryFn: () => api<Receipt>(`/payments/${id}/receipt/`) });
  if (q.isLoading) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const r = q.data!; const c = r.bill.currency;
  return (
    <div className="mx-auto max-w-xl space-y-4">
      <PageHeader title={r.document_type} subtitle={`${r.receipt_number} · ${formatDate(r.issued_at)}`} action={<Button variant="outline" onClick={() => window.print()}>Print</Button>} />
      <Card className="space-y-3">
        <div className="flex justify-between text-sm"><span><b>Issued by:</b> {r.issuer.name} ({r.issuer.role})</span></div>
        <div className="text-sm"><b>Seller:</b> {r.seller.legal_name} · {r.seller.branch}, {r.seller.address}</div>
        <div className="text-sm"><b>Bill:</b> {r.bill.bill_number}</div>
        <table className="w-full text-sm"><thead><tr className="text-left text-muted"><th>Item</th><th>Qty</th><th className="text-right">Amount</th></tr></thead>
          <tbody>{r.bill.items.map((i) => <tr key={i.name}><td>{i.name}</td><td>{i.quantity}</td><td className="text-right">{money(i.line_total, c)}</td></tr>)}</tbody></table>
        <dl className="space-y-1 border-t pt-2 text-sm">
          <div className="flex justify-between"><dt>Subtotal</dt><dd>{money(r.bill.subtotal, c)}</dd></div>
          {r.bill.discounts.map((d) => <div key={d.name} className="flex justify-between text-success-ink"><dt>{d.name}</dt><dd>-{money(d.amount, c)}</dd></div>)}
          <div className="flex justify-between"><dt>Tax ({r.bill.tax_rate_percent}%)</dt><dd>{money(r.bill.tax_total, c)}</dd></div>
          <div className="flex justify-between text-base font-bold"><dt>Paid</dt><dd>{money(r.payment.amount, c)}</dd></div>
          {Number(r.payment.refunded_amount) > 0 && <div className="flex justify-between"><dt>Refunded</dt><dd>{money(r.payment.refunded_amount, c)}</dd></div>}
        </dl>
        <p className="text-xs text-muted">Payment reference: {r.payment.provider_reference}</p>
      </Card>
      <p className="rounded-lg bg-cream p-3 text-xs text-muted">{r.notice}</p>
      <Link to="/support" className="text-sm font-semibold text-brand-strong">Problem with this payment? Contact support →</Link>
    </div>
  );
}
