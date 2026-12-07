import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { BillBreakdown, useAction } from "@/components/shared";
import { Button, Card, Input, Modal, PageHeader } from "@/components/ui";
import { QrScanner, canScanQr } from "@/components/QrScanner";
import { api, newIdempotencyKey } from "@/lib/api";
import { continueCheckout } from "@/lib/checkout";
import type { Bill, Payment } from "@/types";

interface ScanResult { restaurant: string; branch: { id: number; name: string }; table: string | null; open_bills: Bill[] }

/** Flow: find bill (number or QR token) -> backend prices it -> pay. All money is calculated server-side. */
export default function Dining() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [code, setCode] = useState("");
  const [bill, setBill] = useState<Bill | null>(null);
  const [scan, setScan] = useState<ScanResult | null>(null);
  const [key, setKey] = useState(newIdempotencyKey);
  const [error, setError] = useState("");
  const [scanning, setScanning] = useState(false);

  const fail = (e: unknown) => setError(e instanceof Error ? e.message : "Something went wrong.");
  const priceIt = useAction((b: Bill) => api<Bill>(`/billing/bills/${b.id}/price/`, { method: "POST" }), { onSuccess: setBill });

  const lookup = async (raw: string) => {
    setError(""); setScan(null); setBill(null);
    let v = raw.trim();
    try {
      const link = v.match(/\/pay\/([A-Za-z0-9_-]+)\/?(?:[?#].*)?$/); // a scanned bill QR is a /pay/<token> link
      if (link) {
        const b = await api<Bill>(`/billing/shared/${encodeURIComponent(link[1])}/`);
        v = b.bill_number;
      }
      if (/^[A-Z]{2,5}-/i.test(v) || /^\d/.test(v)) {
        const b = await api<Bill>(`/billing/bills/lookup/?number=${encodeURIComponent(v)}`);
        setBill(b); if (b.status === "open") priceIt.mutate(b);
      } else {
        const r = await api<ScanResult>("/dining/scan/", { method: "POST", body: { token: v } });
        setScan(r);
      }
    } catch (err) { fail(err); }
  };
  const find = (e: FormEvent) => { e.preventDefault(); void lookup(code); };
  const onScanned = useCallback((v: string) => { setScanning(false); setCode(v); void lookup(v); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const pay = useAction(async (b: Bill) => {
    const p = await api<Payment>("/payments/checkout/", { method: "POST", body: { bill: b.id }, headers: { "Idempotency-Key": key } });
    return p;
  }, { onSuccess: async (p) => {
    const done = () => nav(`/payment/success?payment=${p.id}`);
    try { if (!(await continueCheckout(p, done))) done(); } catch (e) { fail(e); done(); }
  } });

  const fromLink = params.get("bill");
  useEffect(() => { if (fromLink) { setCode(fromLink); void lookup(fromLink); } }, [fromLink]); // eslint-disable-line react-hooks/exhaustive-deps
  const payable = bill && (bill.status === "priced" && bill.lifecycle !== "expired");
  return (
    <div className="mx-auto max-w-xl">
      <PageHeader title="Pay your bill" subtitle="Enter the bill number from your table or scan code, and Fodee applies your discounts." />
      <Card className="mb-4">
        <form onSubmit={find} className="space-y-3">
          <Input label="Bill number or QR code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="e.g. FD-20261123-0001" />
          {error && <p role="alert" className="field-error">{error}</p>}
          <Button type="submit" className="w-full" disabled={!code.trim()}>Find my bill</Button>
          {canScanQr() && <Button type="button" variant="outline" className="w-full" onClick={() => setScanning(true)}>📷 Scan table QR code</Button>}
        </form>
      </Card>

      <Modal open={scanning} title="Scan QR code" onClose={() => setScanning(false)}><QrScanner onResult={onScanned} onClose={() => setScanning(false)} /></Modal>
      {scan && (
        <Card className="mb-4 space-y-3">
          <p className="font-semibold">{scan.restaurant} · {scan.branch.name}{scan.table && ` · Table ${scan.table}`}</p>
          {scan.open_bills.length === 0 ? <p className="text-muted">No open bill yet. Ask your server to create one.</p>
            : scan.open_bills.map((b) => <button key={b.id} className="btn-outline w-full" onClick={() => { setBill(b); if (b.status === "open") priceIt.mutate(b); }}>{b.bill_number}</button>)}
        </Card>
      )}

      {bill && (
        <Card className="space-y-4">
          <BillBreakdown bill={bill} />
          {bill.lifecycle === "expired" && <p role="alert" className="rounded-lg bg-warning/10 p-3 text-sm">This bill link has expired. Ask the restaurant to reissue it.</p>}
          {bill.status === "paid" && <p className="rounded-lg bg-success/10 p-3 text-sm text-success-ink">This bill is already paid.</p>}
          {payable && <Button className="w-full" loading={pay.isPending} onClick={() => pay.mutate(bill)}>Pay now</Button>}
          {payable && <button className="w-full text-sm text-muted underline" onClick={() => setKey(newIdempotencyKey())}>Start over with a fresh payment attempt</button>}
        </Card>
      )}
    </div>
  );
}
