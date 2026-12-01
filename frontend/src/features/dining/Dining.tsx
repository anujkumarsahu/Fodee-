import { useCallback, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { BillBreakdown, useAction } from "@/components/shared";
import { Button, Card, Input, Modal, PageHeader } from "@/components/ui";
import { QrScanner, canScanQr } from "@/components/QrScanner";
import { api, newIdempotencyKey } from "@/lib/api";
import type { Bill, Payment } from "@/types";

interface ScanResult { restaurant: string; branch: { id: number; name: string }; table: string | null; open_bills: Bill[] }

type RazorpayOptions = Payment["checkout_data"] & {
  key: string;
  order_id: string;
  handler: () => void;
  modal?: { ondismiss: () => void };
}

declare global {
  interface Window {
    Razorpay?: new (options: RazorpayOptions) => { open: () => void };
  }
}

let razorpayScript: Promise<void> | null = null;

function loadRazorpay(): Promise<void> {
  if (window.Razorpay) return Promise.resolve();
  if (!razorpayScript) {
    const loading = new Promise<void>((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://checkout.razorpay.com/v1/checkout.js";
      script.onload = () => resolve();
      script.onerror = () => reject(new Error("Could not load Razorpay checkout. Check your connection and try again."));
      document.body.appendChild(script);
    });
    razorpayScript = loading.catch((error: unknown) => {
      razorpayScript = null;
      throw error;
    });
  }
  const scriptPromise = razorpayScript;
  if (!scriptPromise) throw new Error("Razorpay checkout did not initialize.");
  return scriptPromise;
}

/** Flow: find bill (number or QR token) -> backend prices it -> pay. All money is calculated server-side. */
export default function Dining() {
  const nav = useNavigate();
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
    const v = raw.trim();
    try {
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
    if (p.provider === "stripe") {
      if (!p.checkout_url) { setError("Stripe checkout was not available. Please retry."); return; }
      window.location.assign(p.checkout_url);
      return;
    }
    if (p.provider === "razorpay") {
      try {
        await loadRazorpay();
        if (!window.Razorpay || !p.checkout_data.key || !p.checkout_data.order_id) {
          throw new Error("Razorpay checkout details are incomplete.");
        }
        new window.Razorpay({
          ...p.checkout_data,
          key: p.checkout_data.key,
          order_id: p.checkout_data.order_id,
          handler: () => nav(`/payment/success?payment=${p.id}`),
        }).open();
      } catch (err) { fail(err); }
      return;
    }
    nav(`/payment/success?payment=${p.id}`);
  } });

  const payable = bill && (bill.status === "priced");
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
          {bill.status === "paid" && <p className="rounded-lg bg-success/10 p-3 text-sm text-success-ink">This bill is already paid.</p>}
          {payable && <p className="text-sm text-muted">Secure checkout offers payment methods enabled for this location, such as cards, UPI or net banking.</p>}
          {payable && <Button className="w-full" loading={pay.isPending} onClick={() => pay.mutate(bill)}>Pay now</Button>}
          {payable && <button className="w-full text-sm text-muted underline" onClick={() => setKey(newIdempotencyKey())}>Start over with a fresh payment attempt</button>}
        </Card>
      )}
    </div>
  );
}
