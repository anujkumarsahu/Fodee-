import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { useAction } from "@/components/shared";
import { Badge, Button, Card, DataTable, Input, Loading, Modal, PageHeader } from "@/components/ui";
import { api, list } from "@/lib/api";
import { formatDate, money } from "@/lib/format";
import type { Bill, MenuItem } from "@/types";
import { RestaurantPicker } from "../Picker";
import { useMyRestaurants } from "../useMyRestaurant";

export default function Bills() {
  const m = useMyRestaurants();
  const bid = m.branch?.id;
  const bills = useQuery({ queryKey: ["bills", bid], enabled: !!bid, queryFn: () => list<Bill>(`/billing/bills/?branch=${bid}&ordering=-created_at`) });
  const items = useQuery({ queryKey: ["items", bid], enabled: !!bid, queryFn: () => list<MenuItem>(`/menu/items/?category__branch=${bid}&is_available=true`) });
  const [qty, setQty] = useState<Record<number, number>>({});
  const [qrBill, setQrBill] = useState<Bill | null>(null);
  const lines = Object.entries(qty).filter(([, n]) => n > 0).map(([id, n]) => ({ menu_item_id: Number(id), quantity: n }));
  const create = useAction(() => api<Bill>("/billing/bills/", { method: "POST", body: { branch: bid, items: lines } }),
    { success: "Bill created. Show its QR code to the customer to pay.", invalidate: [["bills", bid]], onSuccess: (bill) => { setQty({}); setQrBill(bill); } });
  const cancel = useAction((b: Bill) => api(`/billing/bills/${b.id}/cancel/`, { method: "POST" }), { success: "Bill cancelled", invalidate: [["bills", bid]] });
  if (m.isLoading) return <Loading />;

  return (
    <div className="space-y-6">
      <PageHeader title="Bills" subtitle="Create a bill for a table; the customer pays it in Fodee." />
      <RestaurantPicker m={m} />
      <Card className="space-y-3">
        <h2 className="text-lg">New bill</h2>
        {items.data?.length ? (
          <div className="grid gap-2 sm:grid-cols-2">
            {items.data.map((i) => (
              <div key={i.id} className="flex items-center justify-between gap-2 rounded-xl border border-line p-2">
                <span className="text-sm">{i.name} · {money(i.price, i.currency)}</span>
                <div className="w-20"><Input label="" aria-label={`Quantity of ${i.name}`} type="number" min={0} value={qty[i.id] ?? 0} onChange={(e) => setQty({ ...qty, [i.id]: Number(e.target.value) })} /></div>
              </div>))}
          </div>) : <p className="text-muted">Add menu items first.</p>}
        <Button disabled={!lines.length} loading={create.isPending} onClick={() => create.mutate(undefined)}>Create bill</Button>
      </Card>
      <DataTable rows={bills.data ?? []} columns={[
        { header: "Bill", cell: (b) => <b>{b.bill_number}</b> },
        { header: "Date", cell: (b) => formatDate(b.created_at) },
        { header: "Subtotal", cell: (b) => money(b.subtotal, b.currency) },
        { header: "Total", cell: (b) => money(b.total_payable, b.currency) },
        { header: "Status", cell: (b) => <Badge value={b.status} /> },
        { header: "Payment QR", cell: (b) => (b.status === "open" || b.status === "priced") ? <Button variant="outline" onClick={() => setQrBill(b)}>Show QR</Button> : null },
        { header: "", cell: (b) => (b.status === "open" || b.status === "priced") ? <Button variant="outline" onClick={() => cancel.mutate(b)}>Cancel</Button> : null },
      ]} />
      <Modal open={!!qrBill} title="Bill payment QR code" onClose={() => setQrBill(null)}>
        {qrBill && <div className="space-y-4 text-center">
          <p>Ask the customer to open <b>Pay your bill</b> in Fodee and scan this code.</p>
          <div className="flex justify-center rounded-xl bg-white p-4">
            <QRCodeSVG value={qrBill.bill_number} size={240} level="M" title={`Payment QR for ${qrBill.bill_number}`} />
          </div>
          <p className="font-semibold">{qrBill.bill_number}</p>
        </div>}
      </Modal>
    </div>
  );
}
