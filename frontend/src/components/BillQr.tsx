import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { Modal } from "@/components/ui";
import type { Bill } from "@/types";

/** QR for a bill. It encodes only the bill's secure, expiring, customer-bound link; no prices or personal data. */
export function BillQr({ bill, onClose }: { bill: Bill | null; onClose: () => void }) {
  const [src, setSrc] = useState("");
  const link = bill?.share_path ? `${window.location.origin}${bill.share_path}` : "";
  useEffect(() => {
    setSrc("");
    if (link) QRCode.toDataURL(link, { width: 280, margin: 2, errorCorrectionLevel: "M" }).then(setSrc, () => setSrc(""));
  }, [link]);
  return (
    <Modal open={!!bill} title={bill ? `Bill ${bill.bill_number}` : "Bill"} onClose={onClose}>
      <div className="space-y-3 text-center">
        {src ? <img src={src} alt={`QR code for bill ${bill?.bill_number}`} className="mx-auto h-64 w-64" /> : <p className="text-muted">Preparing QR…</p>}
        <p className="text-sm text-muted">The customer scans this in Fodee, or types the bill number. Prices are calculated by Fodee, not by this code.</p>
        {link && <p className="break-all text-xs text-muted">{link}</p>}
      </div>
    </Modal>
  );
}
