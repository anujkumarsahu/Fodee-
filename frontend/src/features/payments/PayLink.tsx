import { useEffect, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { Card, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import type { Bill } from "@/types";

/** Opens the secure link/QR a restaurant shared, then continues in the normal pay screen. */
export default function PayLink() {
  const { token = "" } = useParams();
  const [bill, setBill] = useState<Bill | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { api<Bill>(`/billing/shared/${encodeURIComponent(token)}/`).then(setBill, () => setFailed(true)); }, [token]);
  if (bill) return <Navigate to={`/dining?bill=${encodeURIComponent(bill.bill_number)}`} replace />;
  if (failed) return <div className="mx-auto max-w-md"><Card><h1 className="mb-2 text-2xl">Link not valid</h1><p>This bill link is invalid, was replaced, or belongs to someone else. Ask the restaurant for a new link.</p><Link to="/dining" className="mt-3 inline-block font-semibold text-brand-strong">Enter bill number instead</Link></Card></div>;
  return <Loading />;
}
